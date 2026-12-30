#!/usr/bin/env python3
"""dsv411214 逐轮耗时 A/B（在 S1 上跑，打 localhost）。

  ab      不重启，交错切换线程绑核：A = 引擎默认（其余线程和主线程挤在同一个核）/ B = 其余线程移到别的大核。
          每条回复都用新种子，Engram 行要真的从 NVMe 读。
          ARMS=B 时不切换，只在移核状态下测，用来和重启前的 B 组比。
  fixed   固定种子的同一组回复反复跑，不碰绑核，用来跨重启比较只影响 GPU 的旋钮。第 0 遍的 Engram 行要读盘，之后都在内存。
  drafts  同一进程内同一种子跑三遍：开草稿 / 关草稿 / 再关草稿，看回复是否逐字相同。
  report  读一个 ab 结果出表。report2 比较重启前后（两个 fixed 结果 + 两个 ab 结果的 B 组）。

判据是引擎 done 日志的 decode/rounds（每轮毫秒），不数流式分片。与其他请求重叠过的回复不计入。
ab 模式同时把时段内完整跑完、没有重叠的生产请求也记成样本（只记计数，不记内容）。
"""
import json, os, random, re, signal, statistics as st, subprocess, sys, time, urllib.request
from datetime import datetime

def ols(X, y):
    """最小二乘，返回 (系数, 标准误)。"""
    n, p = len(y), len(X[0]); A = [[sum(r[i] * r[j] for r in X) for j in range(p)] + [float(i == j) for j in range(p)] for i in range(p)]
    for i in range(p):
        k = max(range(i, p), key=lambda r: abs(A[r][i])); A[i], A[k] = A[k], A[i]; d = A[i][i]; A[i] = [v / d for v in A[i]]
        for r in range(p):
            if r != i: f = A[r][i]; A[r] = [a - f * b for a, b in zip(A[r], A[i])]
    inv = [r[p:] for r in A]; c = [sum(r[j] * v for r, v in zip(X, y)) for j in range(p)]; b = [sum(inv[i][j] * c[j] for j in range(p)) for i in range(p)]
    s2 = sum((v - sum(a * q for a, q in zip(r, b))) ** 2 for r, v in zip(X, y)) / max(n - p, 1); return b, [(s2 * inv[i][i]) ** .5 for i in range(p)]
def msr(r): return 1000 * r["decode"] / r["rounds"]
def load(p):
    """最后一条探针一律不计：结算时可能有请求还没写 done 日志，与它的重叠认不出来（探针只在空闲时发，所以只有最后一条会这样）。"""
    R = [json.loads(l) for l in open(p)]; last = max((r for r in R if r["t"] == "probe"), key=lambda r: r["s"], default=None)
    if last: last["clean"] = False
    return R
def effect(v, name):
    a, b = [msr(r) for r in v if r["arm"] == "A"], [msr(r) for r in v if r["arm"] == "B"]
    if min(len(a), len(b)) < 4: print(f"  {name}: A {len(a)} / B {len(b)} 条，样本不够"); return
    m = [st.mean(r[k] for r in v) for k in ("dr", "tr", "ctx")]
    X = [[1.0, float(r["arm"] == "B"), r["dr"] - m[0], r["tr"] - m[1]] + ([r["ctx"] - m[2]] if name != "探针" else []) for r in v]
    c, s = ols(X, [msr(r) for r in v])
    b0, _ = ols([[1.0] + x[2:] for x in X], [msr(r) for r in v]); res = [msr(r) - sum(p * q for p, q in zip(b0, [1.0] + x[2:])) for r, x in zip(v, X)]
    arm = {r["block"]: r["arm"] for r in v}; ks, labels, rnd = list(arm), list(arm.values()), random.Random(1)
    gap = lambda m: st.mean(e for e, r in zip(res, v) if m[r["block"]] == "B") - st.mean(e for e, r in zip(res, v) if m[r["block"]] == "A")
    hit = sum(abs(gap(dict(zip(ks, rnd.sample(labels, len(labels)))))) >= abs(gap(arm)) for _ in range(5000)) / 5000
    print(f"  {name}: A {st.mean(a):.3f} (n={len(a)}) / B {st.mean(b):.3f} (n={len(b)}) ms/round；直接差 {st.mean(b)-st.mean(a):+.3f} ± {(st.variance(a)/len(a)+st.variance(b)/len(b))**.5:.3f}；校正每轮草稿与接受数后 {c[1]:+.3f} ± {s[1]:.3f}（{100*c[1]/st.mean(a):+.2f}%），按时段置换检验 p={hit:.4f}")
def derive(r):
    acc, dra = map(int, r["acc"].split("/")); r.update(dr=dra / r["rounds"], tr=r["tokens"] / r["rounds"], ctx=r["prompt"] / 1e4); return r
def report(path):
    R = load(path); P = [derive(r) for r in R if r["t"] == "probe" and r.get("clean")]; O = [derive(r) for r in R if r["t"] == "other" and r.get("clean")]
    B = [r for r in R if r["t"] == "block" and "w" in r]; print(f"{path}: {len(B)} 个时段，{sum(b['e']-b['s'] for b in B)/60:.1f} min"); effect(P, "探针"); effect(O, "生产请求")
    for arm in "AB":
        b = [x for x in B if x["arm"] == arm]; n = sum(x["rounds"] for x in b) or 1
        print(f"  {arm}: {n} 轮（含生产）；每轮排队等 CPU 的毫秒数 " + "，".join(f"{h} 主线程 {sum(x['w'][i][0] for x in b)/1e6/n:.3f} / 其他线程 {sum(x['w'][i][1] for x in b)/1e6/n:.3f}" for i, h in enumerate(("S1", "S2"))) + "；主线程每轮被抢占 " + " / ".join(f"{sum(x['w'][i][2] for x in b)/n:.2f}" for i in (0, 1)) + " 次")
def report2(f1, f2, a1, a2):
    get = lambda p, ok: [derive(r) for r in load(p) if r["t"] == "probe" and r.get("clean") and ok(r)]
    F = [get(p, lambda r: r.get("rep", 0) > 0) for p in (f1, f2)]; N = [get(p, lambda r: r["arm"] == "B") for p in (a1, a2)]
    text = [{k: {r["sha"] for r in v if r["k"] == k} for k in {r["k"] for r in v}} for v in F]; ks = set(text[0]) & set(text[1])
    print(f"同一种子重启前后回复一致：{sum(text[0][k] == text[1][k] for k in ks)}/{len(ks)}（重启后草稿成本表重测，草稿决策变了，见 README；所以下面都按独立样本算）")
    print("下面的 A = 重启前，B = 重启后，都在移核状态")
    for name, (x, y) in (("新种子，行要读盘", N), ("固定种子，行在内存", F)):
        print(name); v = [dict(r, arm=arm, block=(arm, r.get("block"), r.get("rep"))) for arm, g in (("A", x), ("B", y)) for r in g]; effect(v, "探针")
        d = [st.mean(c) - msr(r) for r in x if (c := [msr(q) for q in y if abs(q["dr"] - r["dr"]) <= .12 and abs(q["tr"] - r["tr"]) <= .12])]
        if len(d) > 2: print(f"  按每轮草稿数与 token 数匹配（各 ±0.12）：{st.mean(d):+.3f} ± {st.stdev(d)/len(d)**.5:.3f} ms/round（{len(d)} 条有匹配）")
        for lab, f in (("每轮草稿数", lambda r: r["dr"]), ("每 token 毫秒（未校正）", lambda r: 1000 * r["decode"] / r["tokens"])):
            p, q = [f(r) for r in x], [f(r) for r in y]; print(f"  {lab}：{st.mean(p):.3f} → {st.mean(q):.3f}，差 {st.mean(q)-st.mean(p):+.3f} ± {(st.variance(p)/len(p)+st.variance(q)/len(q))**.5:.3f}")
if sys.argv[1] == "report": report(sys.argv[2]); sys.exit()
if sys.argv[1] == "report2": report2(*sys.argv[2:6]); sys.exit()

MODE, OUT = sys.argv[1], sys.argv[2]
MODEL, C, PORT = os.environ["MODEL"], os.environ["CONTAINER"], os.environ.get("PORT", "8000"); BASE = f"http://127.0.0.1:{PORT}"
PEER, PLAN, FAST = os.environ.get("PEER", "admin@192.168.200.102"), os.environ.get("PLAN", "19"), os.environ.get("FAST", "5-9,15-17")
TOK, MAXS = int(os.environ.get("TOK", "128")), int(os.environ.get("MAXS", "1500"))
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ControlMaster=auto", "-o", "ControlPersist=120", "-o", "ControlPath=/tmp/cc-ab-%C", PEER]
served = json.load(urllib.request.urlopen(BASE + "/v1/models", timeout=10))["data"][0]["id"]; assert served == MODEL, f"/v1/models 报 {served}，不是 {MODEL}"
WHO = ["a lighthouse keeper", "a night train", "a clockmaker", "a flooded library", "a mountain post office", "a retired cartographer", "a glass orchard", "a desert radio station",
       "an island ferry", "a winter market", "a broken observatory", "a paper bridge", "a beekeeper", "an abandoned cinema", "a river pilot", "a salt mine choir"]
CTX = "".join(open(f"/home/admin/dsv41-1214-recipe/{f}", errors="replace").read() for f in ("README.md", "CHANGELOG.md"))[:110000]
R = []; t0 = time.time()

def metric(*names):
    m = urllib.request.urlopen(BASE + "/metrics", timeout=5).read().decode(); return [float(re.search(rf"^tensorfold:{n}(?:{{[^}}]*}})? (\S+)", m, re.M)[1]) for n in names]
def ask(k, seed, until, tokens=TOK, extra=None, **tag):
    idle = 0
    while idle < 2:  # 连续两次（0.4 s）空闲才发
        if time.time() > until: return False
        idle = idle + 1 if metric("requests_running")[0] == 0 else 0
        if idle < 2: time.sleep(.4)
    body = {"model": MODEL, "stream": True, "max_tokens": tokens, "temperature": 1.0, "top_k": 20, "seed": seed, "messages": [
        {"role": "user", "content": CTX + f"\n\n---\nIgnore the document above. Write an original story about {WHO[k % len(WHO)]}. Start right away, variation {seed}."}], **(extra or {})}
    s = time.time(); rid = None
    with urllib.request.urlopen(urllib.request.Request(BASE + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=180) as f:
        for l in f:
            if rid is None and l.startswith(b"data: {"): rid = json.loads(l[6:])["id"]
    R.append(dict(t="probe", k=k, seed=seed, id=rid, s=s, e=time.time(), **tag)); return True

NODE = r'''P=$(pgrep -x tensorfold-dsv4 || pgrep -x tf-dsv41)
E=$(for t in /proc/$P/task/*; do a=$(awk '/Cpus_allowed_list/{print $2}' $t/status 2>/dev/null); [ "$a" = PLAN ] && echo "$(awk '{print $14}' $t/stat) ${t##*/}"; done | sort -rn | head -1 | awk '{print $2}')
each() { for t in /proc/$P/task/*; do i=${t##*/}; [ "$i" = "$E" ] && continue; a=$(awk '/Cpus_allowed_list/{print $2}' $t/status 2>/dev/null); case "$a" in PLAN|FAST) "$@";; esac; done; }
'''.replace("PLAN", PLAN).replace("FAST", FAST)
SET = NODE + 'mv1() { [ "$a" = "$T" ] || taskset -pc "$T" "$i" >/dev/null 2>&1; }; T=%s; each mv1; echo "$E"'
WAIT = NODE + r'''s=0; add() { s=$((s+$(awk '{print $2}' $t/schedstat 2>/dev/null || echo 0))); }; each add; echo "$(awk '{print $2}' /proc/$P/task/$E/schedstat) $s $(awk '/^nonvol/{print $2}' /proc/$P/task/$E/status)"'''
def both(script):
    a = subprocess.Popen(["sudo", "-n", "bash", "-c", script], stdout=subprocess.PIPE, text=True); b = subprocess.run(SSH + ["sudo -n bash -s"], input=script, stdout=subprocess.PIPE, text=True, timeout=20)
    return a.communicate(timeout=20)[0].strip(), b.stdout.strip()
def found():  # 运行前其他线程在哪，结束时就放回哪
    return PLAN if PLAN in both(NODE + 'pr() { echo "$a"; }; each pr')[0].split() else FAST
def state(): return time.time(), metric("decode_rounds_total")[0], [[int(x) for x in s.split()] for s in both(WAIT)]

def fill():
    """从引擎日志补每条探针的计数，并收集时段内的生产请求；判断有没有重叠。"""
    global R
    time.sleep(.5); o = subprocess.run(["docker", "logs", "-t", "--since", str(int(t0) - 60), C], capture_output=True, text=True); D = {}
    for l in (o.stdout + o.stderr).splitlines():
        m = re.match(r"(\S+?)(\.\d+)?Z .*done (chatcmpl-\S+) (.*)", l)
        if m: d = dict(re.findall(r"(\S+?)=(\S+)", m[4])); e = datetime.fromisoformat(m[1] + "+00:00").timestamp() + float(m[2] or 0); D[m[3]] = (e - float(d["elapsed"]), e, d)
    def nums(d): return dict(prompt=int(d["prompt"]), cached=int(d["cached"]), tokens=int(d["tokens"]), rounds=int(d["rounds"]), decode=float(d["decode"]), ttft=float(d["ttft"]), acc=d["accepted"], sha=d["sha"])
    R = [r for r in R if r["t"] != "other"]; mine = {r["id"]: r for r in R if r["t"] == "probe"}; blocks = [r for r in R if r["t"] == "block" and "e" in r]
    for i, (s, e, d) in D.items():
        r = mine.get(i)
        if r is None:
            b = next((b for b in blocks if b["s"] <= s and e <= b["e"]), None)
            if b is None or int(d["rounds"]) < 40: continue
            r = dict(t="other", arm=b["arm"], block=b["block"], s=s, e=e); R.append(r)
        r.update(nums(d)); r["clean"] = r["rounds"] >= 25 and not any(j != i and min(e2, e) > max(s2, s) for j, (s2, e2, _) in D.items()); r.pop("sha" if r["t"] == "other" else "", None)
    with open(OUT, "w") as f: f.writelines(json.dumps(r) + "\n" for r in R)
def clean(**kw): return sum(r["t"] == "probe" and r.get("clean", False) and all(r.get(k) == v for k, v in kw.items()) for r in R)
def say(*a): print(datetime.now().strftime("%T"), *a, flush=True)

signal.signal(signal.SIGTERM, lambda *_: sys.exit(143)); say("start", MODE, "tokens", TOK); ask(0, 1, t0 + 60, 8, arm="warm")  # 上下文进前缀缓存
if MODE == "ab":
    target, per, bs, b, seed = int(os.environ.get("TARGET", "40")), int(os.environ.get("PER", "4")), int(os.environ.get("BLOCK_S", "75")), 0, int(t0) % 100000 * 1000
    arms = os.environ.get("ARMS", "ABBA"); orig = found()
    try:
        while time.time() - t0 < MAXS and not (b % len(arms) == 0 and min(clean(arm=a) for a in arms) >= target):
            arm = arms[b % len(arms)]; e = both(SET % (PLAN if arm == "A" else FAST)); s, n, w = state(); R.append(dict(t="block", arm=arm, block=b, s=s)); i = 0
            while time.time() < s + bs and (i < per or time.time() < s + bs / 2):
                if ask(seed, seed, s + bs, arm=arm, block=b): seed += 1; i += 1
            e2, n2, w2 = state(); next(r for r in R if r["t"] == "block" and r["block"] == b).update(e=e2, rounds=n2 - n, w=[[y - x for x, y in zip(p, q)] for p, q in zip(w, w2)]); fill(); b += 1
            say("block", b - 1, arm, e, "clean probes A/B", clean(arm="A"), clean(arm="B"), "clean others", sum(r["t"] == "other" and r["clean"] for r in R))
    finally: both(SET % orig); fill()  # 测完或被中断都恢复原样
    if "A" in arms: report(OUT)
elif MODE == "drafts":
    for g in ("on", "off", "off2"): [ask(k, 7000 + k, t0 + MAXS, extra={} if g == "on" else {"draft": False}, g=g) for k in range(8)]
    fill(); sha = {g: {r["k"]: r["sha"] for r in R if r.get("g") == g} for g in ("on", "off", "off2")}; same = lambda a, b: sum(sha[a][k] == sha[b][k] for k in range(8))
    print(f"同一种子回复一致：开草稿 vs 关草稿 {same('on', 'off')}/8，关草稿跑两遍 {same('off', 'off2')}/8")
else:
    K, need = int(os.environ.get("K", "12")), int(os.environ.get("NEED", "3")); rep = 0
    while time.time() - t0 < MAXS and (todo := [k for k in range(K) if rep == 0 or clean(k=k) - clean(k=k, rep=0) < need]):
        for k in todo: ask(k, 7000 + k, t0 + MAXS, rep=rep)   # rep 0 是预热：把要用的 Engram 行读进内存
        fill(); rep += 1; say("sweep", rep, "clean", clean() - clean(rep=0), "of", K * need)
    v = {}; [v.setdefault(r["k"], []).append(r) for r in R if r["t"] == "probe" and r.get("clean") and r.get("rep", 0) > 0]
    print("回复与轮数完全可复现的 prompt:", sum(len({(r["sha"], r["rounds"]) for r in x}) == 1 for x in v.values()), "/", len(v), "| ms/round", round(st.mean(st.mean(map(msr, x)) for x in v.values()), 3), "| prompt 内标准差", round(st.mean(st.stdev(map(msr, x)) for x in v.values() if len(x) > 1), 3))
