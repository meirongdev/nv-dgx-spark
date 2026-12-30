#!/usr/bin/env python3
"""从引擎日志统计思考段循环：占多少、是否一轮传一轮、服务端折叠和改温度各发生了多少次。只读计数，不读内容。

    docker logs -t --since 48h dsv41-1214-exl3-tf 2>&1 | python3 -I loops.py          # 在 S1 上
    python3 -I loops.py done.log.gz                                                    # 或读存下来的日志

「下一轮」按 prompt 长度和缓存命中量配对：下一条 prompt 更长、增长不到 40K，且命中了这一条的 prompt。
只看 prompt 超过 5,000 token 的请求；写满 20 万 token 以上的失控回复不计。
"""
import collections, datetime, gzip, re, statistics, sys

src = gzip.open(sys.argv[1], "rt", errors="replace") if len(sys.argv) > 1 else sys.stdin
R, folds, temps = [], [], collections.Counter()
for l in src:
    if "] fold " in l and (m := re.search(r"turns=(\d+) bytes=(\d+)", l)): folds.append((int(m[1]), int(m[2])))
    if "] temperature " in l and (m := re.search(r"asked=(\S+) used=(\S+)", l)): temps[m[1] + " → " + m[2]] += 1
    m = re.search(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?\S* .*\] done ", l)
    if not m: continue
    d = dict(re.findall(r"(\S+?)=(\S+)", l))
    if int(d["prompt"]) <= 5000 or int(d["tokens"]) >= 200000: continue
    e = datetime.datetime.fromisoformat(m[1]).timestamp() + float(m[2] or 0)
    R.append(dict(start=e - float(d["elapsed"]), end=e, p=int(d["prompt"]), c=int(d["cached"]), n=int(d["tokens"]), loop="loop" in d, dec=float(d["decode"]), total=float(d["elapsed"])))
R.sort(key=lambda r: r["start"]); after = {True: [0, 0], False: [0, 0]}
for i, r in enumerate(R):
    for s in R[i + 1:i + 400]:
        if s["start"] < r["end"] - .05: continue
        if s["start"] > r["end"] + 900: break
        if r["p"] < s["p"] < r["p"] + 40000 + r["n"] and r["p"] - 600 <= s["c"] <= r["p"] + r["n"] + 64:
            after[r["loop"]][0] += s["loop"]; after[r["loop"]][1] += 1; break
L = [r for r in R if r["loop"]]; pct = lambda a, b: f"{a}/{b} = {100 * a / max(b, 1):.1f}%"
print(f"请求 {len(R)} 条，循环 {pct(len(L), len(R))}；循环回复的 decode 占全部请求时间 {100 * sum(r['dec'] for r in L) / max(sum(r['total'] for r in R), 1):.1f}%")
if L: print(f"循环回复：中位 {statistics.median(r['n'] for r in L):.0f} token，平均 decode {statistics.mean(r['dec'] for r in L):.1f} s")
print(f"下一轮也循环：循环轮之后 {pct(*after[True])}，正常轮之后 {pct(*after[False])}")
print(f"折叠过历史的请求 {len(folds)} 条" + (f"，每条折 {statistics.mean(t for t, _ in folds):.1f} 轮、省 {statistics.mean(b for _, b in folds):.0f} 字节" if folds else ""))
print("被改写的 temperature（请求 → 实际）：", dict(temps.most_common(12)) or "无")
