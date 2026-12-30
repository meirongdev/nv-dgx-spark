#!/usr/bin/env python3
"""dsv411214 重建镜像前后的对比（在 S1 上跑，打 localhost）。

  run OUT.jsonl      greedy：关思考、关草稿（"draft": false）、temperature 0 的固定 prompt，短 6 条 + 长 2 条，看输出是否逐 token 相同；
                     cold：同一段长文本，开头一行每次不同，前缀缓存不命中，测 prompt 处理速度。
                     长贪心 prompt 两边相同。NVMe 会话缓存按引擎选项分目录，升级后不会命中旧的（compare 会列出 cached 核对）。
                     ONLY=short 只跑短 prompt，SHORT_REPS=n 重复 n 遍（刚启动的几分钟偏慢，要等稳定再测）。
  compare A B        两次结果逐条比 sha，并比较 cold 的 tok/s。

计数和哈希一律取自引擎 done 日志；引擎空闲 0.4 s 才发，与别的长请求重叠的 cold 样本不计。
"""
import json, os, re, statistics as st, subprocess, sys, time, urllib.request

def load(p): return [json.loads(l) for l in open(p)]
if sys.argv[1] == "compare":
    A, B = load(sys.argv[2]), load(sys.argv[3]); key = lambda r: (r["g"], r["k"])
    a, b = ({key(r): r for r in R if r["g"] in ("short", "long")} for R in (A, B)); ks = [k for k in a if k in b]
    for g in ("short", "long"):
        v = [k for k in ks if k[0] == g]; print(f"{g}: 贪心、关草稿的回复逐 token 相同 {sum(a[k]['sha'] == b[k]['sha'] for k in v)}/{len(v)}，cached = {sorted({r[k]['cached'] for r in (a, b) for k in v})}")
    for n in sorted({r["prompt"] for r in A if r["g"] == "cold"}):
        x, y = ([(r["prompt"] - r["cached"]) / r["ttft"] for r in R if r["g"] == "cold" and r["clean"] and abs(r["prompt"] - n) < 16] for R in (A, B))
        if x and y: print(f"cold {n} tok（只算没命中缓存的部分）: {st.mean(x):.0f} (n={len(x)}, {min(x):.0f}–{max(x):.0f}) → {st.mean(y):.0f} (n={len(y)}, {min(y):.0f}–{max(y):.0f}) tok/s，{100 * (st.mean(y) / st.mean(x) - 1):+.1f}%")
    sys.exit()

OUT = sys.argv[2]; MODEL, C = os.environ["MODEL"], os.environ["CONTAINER"]; BASE = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}"
served = json.load(urllib.request.urlopen(BASE + "/v1/models", timeout=10))["data"][0]["id"]; assert served == MODEL, f"/v1/models 报 {served}，不是 {MODEL}"
TEXT = os.environ.get("TEXT", "/home/admin/bench-20261230/r3/text.txt")
if not os.path.exists(TEXT):
    d = "/home/admin/dsv41-1214-recipe/zig/patches-upstream"; s = "".join(open(f"{d}/{f}", errors="replace").read() for f in sorted(os.listdir(d)) if f < "0040")
    open(TEXT, "w").write(s[:320000])
T = open(TEXT).read(); SIZES = {"32k": 96000, "96k": 290000}; tag = int(time.time())
WHO = ["a lighthouse keeper", "a night train", "a clockmaker", "a flooded library", "a mountain post office", "a retired cartographer"]
R = []; t0 = time.time()

def running(): return float(re.search(r"^tensorfold:requests_running(?:{[^}]*})? (\S+)", urllib.request.urlopen(BASE + "/metrics", timeout=5).read().decode(), re.M)[1])
def ask(g, k, text, tokens, **extra):
    idle = 0
    while idle < 2:
        idle = idle + 1 if running() == 0 else 0
        if idle < 2: time.sleep(.4)
    body = {"model": MODEL, "max_tokens": tokens, "temperature": 0, "draft": False, "chat_template_kwargs": {"enable_thinking": False}, "messages": [{"role": "user", "content": text}], **extra}
    r = json.load(urllib.request.urlopen(urllib.request.Request(BASE + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=300))
    R.append(dict(g=g, k=k, id=r["id"])); print(time.strftime("%T"), g, k, flush=True)

ask("warm", 0, "Say hi.", 8)
for _ in range(int(os.environ.get("SHORT_REPS", "1"))):
    for k, w in enumerate(WHO): ask("short", k, f"Write a 120 word story about {w}.", 120)
if os.environ.get("ONLY") == "short": SIZES = {}   # 只复测每轮 1 行的耗时，约 40 s
for k, n in SIZES.items(): ask("long", k, T[:n] + "\n\n---\nIgnore the diffs above. Write a 60 word story about a glass orchard.", 64)
for i in range(int(os.environ.get("REPS", "2"))):
    for k, n in SIZES.items(): ask("cold", k, f"Run {tag + i}.\n" + T[:n] + "\n\n---\nReply with one word.", 1)

time.sleep(.5); o = subprocess.run(["docker", "logs", "--since", str(int(t0) - 5), "-t", C], capture_output=True, text=True); D = {}
for l in (o.stdout + o.stderr).splitlines():
    m = re.match(r"(\S+?)(\.\d+)?Z .*done (chatcmpl-\S+) (.*)", l)
    if m:
        d = dict(re.findall(r"(\S+?)=(\S+)", m[4])); e = time.mktime(time.strptime(m[1], "%Y-%m-%dT%H:%M:%S")) + float(m[2] or 0); D[m[3]] = (e - float(d["elapsed"]), e, d)
with open(OUT, "w") as f:
    for r in R:
        s, e, d = D[r["id"]]; r.update(prompt=int(d["prompt"]), cached=int(d["cached"]), tokens=int(d["tokens"]), rounds=int(d["rounds"]), ttft=float(d["ttft"]), decode=float(d["decode"]), sha=d["sha"])
        r["clean"] = not any(i != r["id"] and int(d2["prompt"]) > 500 and min(e2, e) > max(s2, s) for i, (s2, e2, d2) in D.items()); f.write(json.dumps(r) + "\n")
for r in R: print(r["g"], r["k"], f"prompt={r['prompt']} cached={r['cached']} ttft={r['ttft']:.2f} tokens={r['tokens']} sha={r['sha']} clean={r['clean']}", f"{r['prompt'] / r['ttft']:.0f} tok/s" if r["g"] != "short" else f"{1000 * r['decode'] / max(r['rounds'], 1):.2f} ms/round")
print(f"{time.time() - t0:.0f} s")
