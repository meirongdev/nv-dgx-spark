#!/usr/bin/env bash
# 取 DeepSeek-V4.1-Flash-1214 的两份输入到**本节点**:
#   1. Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw @ deadcf39  (41 片 safetensors + 配置, ~199 GiB)
#      落盘至 MODEL_DIR (/home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw),
#      与 MiaAI-Lab 1214 recipe 默认 MODEL_DIR / WORKER_MODEL_DIR 一致。
#   2. deepseek-ai/DeepSeek-V4.1-Flash-1214 @ 1589ebaa 的 Engram 两张表
#      (model-00047/00048 + config.json + index, ~189 GiB)
#      落盘至 HF cache 布局 ($HF_HUB/models--deepseek-ai--DeepSeek-V4.1-Flash-1214/snapshots/<rev>/),
#      上游 prepare.sh 无法访问 HF 时走 "checking files already here" 分支。
#
# 校验: 每个 LFS 文件逐字节比对 size + sha256; 每个小文件逐字节比对 git blob sha1。
# 幂等: modelscope 自带断点续传; 已校验文件记在 $STAGING/<key>/.verified/ 不重复算 sha256。
# 在 tmux 里跑(Tailscale DERP 易断)。
set -uo pipefail

MS_BIN="${MS_BIN:-/home/admin/modelscope-venv/bin/modelscope}"
HF_HUB="${HF_HUB:-/home/admin/.cache/huggingface/hub}"
MODEL_DIR="${MODEL_DIR:-/home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw}"
MANIFEST="${MANIFEST:-/home/admin/dsv411214-weights-manifest.json}"
HF_SMALL_ENDPOINT="${HF_SMALL_ENDPOINT:-https://hf-mirror.com}"
STAGING="${STAGING:-/home/admin/.cache/dsv411214-staging}"
ATTEMPTS="${ATTEMPTS:-500}"
WORKERS="${WORKERS:-4}"
ONLY="${ONLY:-model engram}"

[ -x "$MS_BIN" ]   || { echo "FAIL: 找不到 modelscope CLI: $MS_BIN"; exit 1; }
[ -f "$MANIFEST" ] || { echo "FAIL: 缺少校验清单 $MANIFEST"; exit 1; }

field() { python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]][sys.argv[3]])' "$MANIFEST" "$1" "$2"; }

echo "=== DeepSeek-V4.1-Flash-1214 权重获取 @ $(hostname) $(date '+%F %T') ==="

for key in $ONLY; do
    repo=$(field "$key" repo); rev=$(field "$key" revision)
    if [ "$key" = "model" ]; then
        snap="$MODEL_DIR"
        mkdir -p "$snap" || exit 1
    else
        cache="$HF_HUB/models--${repo//\//--}"
        snap="$cache/snapshots/$rev"
        mkdir -p "$snap" "$cache/refs" || exit 1
        printf '%s' "$rev" > "$cache/refs/main"
    fi
    stage="$STAGING/$key"
    mkdir -p "$stage" || exit 1
    echo; echo "--- [$key] $repo @ ${rev:0:8} → $snap"

    # 大文件: 清单里有 sha256 的 (LFS)
    mapfile -t big < <(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))[sys.argv[2]]["files"]; [print(k) for k,v in sorted(d.items()) if v["sha256"]]' "$MANIFEST" "$key")
    todo=()
    for f in "${big[@]}"; do [ -f "$snap/$f" ] || todo+=("$f"); done
    echo "[$key] LFS 文件 ${#big[@]} 个,已就位 $(( ${#big[@]} - ${#todo[@]} )),待下 ${#todo[@]}"
    if (( ${#todo[@]} )); then
        for ((i = 1; i <= ATTEMPTS; i++)); do
            if "$MS_BIN" download --model "$repo" --local_dir "$stage" --max-workers "$WORKERS" --include "${todo[@]}"; then
                echo "[$key][$i] modelscope download OK"; break
            fi
            echo "[$key][$i/$ATTEMPTS] 断开,$(du -sh "$stage" 2>/dev/null | cut -f1) 已落盘,5s 后续传"; sleep 5
        done
        (( i <= ATTEMPTS )) || { echo "FAIL: [$key] $ATTEMPTS 轮后仍未取齐"; exit 1; }
    fi

    # 校验: size + sha256, 并行; 过了才 mv 进 snap (同一文件系统, atomic rename)
    python3 -I - "$MANIFEST" "$key" "$stage" "$snap" "$WORKERS" <<'PY' || exit 1
import hashlib, json, os, sys
from concurrent.futures import ThreadPoolExecutor
manifest, key, stage, snap, workers = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
files = {k: v for k, v in json.load(open(manifest))[key]["files"].items() if v["sha256"]}
def check(name):
    want = files[name]
    dst = os.path.join(snap, name)
    stamp = os.path.join(stage, ".verified", name + ".sha256")
    if os.path.isfile(dst) and os.path.isfile(stamp) and open(stamp).read().strip() == want["sha256"]:
        return name, "ok (cached)"
    src = dst if os.path.isfile(dst) else os.path.join(stage, name)
    if not os.path.isfile(src):
        return name, "MISSING"
    size = os.path.getsize(src)
    if size != want["size"]:
        return name, f"SIZE {size} != {want['size']}"
    h = hashlib.sha256()
    with open(src, "rb") as fh:
        for chunk in iter(lambda: fh.read(64 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != want["sha256"]:
        return name, f"SHA256 {h.hexdigest()[:16]} != {want['sha256'][:16]}"
    if src != dst:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(src, dst)
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    open(stamp, "w").write(want["sha256"] + "\n")
    return name, "ok"
bad = 0
with ThreadPoolExecutor(workers) as ex:
    for name, res in ex.map(check, sorted(files)):
        if not res.startswith("ok"):
            bad += 1
            print(f"  !! {name}: {res}")
print(f"[{key}] LFS 校验: {len(files) - bad}/{len(files)} 通过 (size + sha256)")
sys.exit(1 if bad else 0)
PY

    # 小文件: 先 ModelScope master (国内极快), 不匹配再退 hf-mirror 按钉住 revision 取, 均按 HF git blob sha1 校验
    python3 -I - "$MANIFEST" "$key" "$snap" "$HF_SMALL_ENDPOINT" <<'PY' || exit 1
import hashlib, json, os, sys, urllib.request, urllib.parse
manifest, key, snap, endpoint = sys.argv[1:5]
d = json.load(open(manifest))[key]
files = {k: v for k, v in d["files"].items() if not v["sha256"]}
def git_oid(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
bad = 0
for name, want in sorted(files.items()):
    dst = os.path.join(snap, name)
    if os.path.isfile(dst) and git_oid(open(dst, "rb").read()) == want["oid"]:
        continue
    urls = [
        f"https://modelscope.cn/models/{d['repo']}/resolve/master/{urllib.parse.quote(name)}",
        f"{endpoint}/{d['repo']}/resolve/{d['revision']}/{urllib.parse.quote(name)}",
    ]
    data, err = None, None
    for url in urls:
        for _ in range(3):
            try:
                rq = urllib.request.Request(url, headers={"User-Agent": "dsv411214-fetch/1.0"})
                data = urllib.request.urlopen(rq, timeout=120).read()
                if git_oid(data) == want["oid"]:
                    break
                err, data = f"git oid mismatch from {url}", None
            except Exception as e:
                err = e
        if data is not None:
            break
    if data is None:
        bad += 1
        print(f"  !! {name}: {err}")
        continue
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst + ".part", "wb") as fh:
        fh.write(data)
    os.replace(dst + ".part", dst)
print(f"[{key}] 小文件: {len(files) - bad}/{len(files)} 通过 (git blob sha1)")
sys.exit(1 if bad else 0)
PY
    echo "[$key] DONE: $(du -shL "$snap" | cut -f1) in $snap"
done

echo; echo "=== 全部通过 $(date '+%F %T') ==="
