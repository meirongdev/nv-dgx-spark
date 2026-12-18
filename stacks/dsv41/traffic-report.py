#!/usr/bin/env python3
# ============================================================
# traffic-report.py —— dsv41 真实流量的一份体检报告,给 tuning-cn.md 的"测量记录"用。
#
# 为什么存在:调优前后要用**同一套口径**对比。2026-11-15 第一次做这份分析时,口径散落在
# 几段临时脚本里;这里把它们固定下来,改完参数后重跑同一个命令即可对比。
#
#   python3 stacks/dsv41/traffic-report.py                 # 从容器本次启动算起
#   python3 stacks/dsv41/traffic-report.py --since 3h      # 最近 3 小时(docker logs --since 的写法)
#   python3 stacks/dsv41/traffic-report.py --no-prom       # 不查 homelab Prometheus
#   python3 stacks/dsv41/traffic-report.py --log saved.log # 分析一份存下来的 docker logs
#
# 两个数据源,都是只读:
#   1. S1 上 rank0 容器的 docker logs —— 每个请求的 done / ended 行、prompt cache 行、graph 行。
#      ⚠️ 上游让 docker 按 100m × 3 轮转日志,忙的时候能回看的时间有限;要跨很长的窗口就先 --log 存一份。
#   2. homelab Prometheus 的 tensorfold:* 与 node_exporter 指标(kubectl --context,见 AGENTS.md / 记忆)。
#      ⚠️ Prometheus 不区分请求来源:网关健康检查也算在首字时间里。日志部分会把它们单独拎出来。
#
# "探测"的定义:prompt < 100 token 的请求 —— 网关(LiteLLM)每 30 s 对两个模型组各发一次 16 token 探测,
# prompt 36 / 38 token。它们不是用户流量,但它们**超时**是有意义的:网关据此判 DGX 不健康。
# ============================================================
import argparse, json, os, re, statistics, subprocess, sys, urllib.parse
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE_MAX_PROMPT = 100       # 低于这个 prompt 长度视为网关健康检查
PROBE_TIMEOUT_S = 29         # 网关对 DGX 的探测超时是 30 s(homelab litellm.yaml)
COLD_MIN = 8192              # "冷 prefill":cached=0 且 prompt ≥ 8K
BIG_RECOMPUTE = 16384        # 续接但重算 ≥ 16K 的请求
RUNAWAY = 16384              # 一个回复生成 > 16K token,视作失控思考的候选
PROM = "/api/v1/namespaces/monitoring/services/kube-prometheus-stack-prometheus:9090/proxy/api/v1/query"


def stack_env():
    out = subprocess.run(["bash", "-c", f'set -a; . "{HERE}/stack.env"; set +a; '
                          'for v in STACK_HEAD STACK_CONTAINERS STACK_GPU_NODES; do printf "%s=%s\\n" "$v" "${!v}"; done'],
                         capture_output=True, text=True, check=True).stdout
    return dict(l.split("=", 1) for l in out.splitlines())


def ssh(host, cmd, tries=3):
    # Mac → 节点走 Tailscale,常落在 DERP 中继上(2026-11-16 实测一次 port 22 超时、几十秒后又好了),所以重试几次
    user = os.environ.get("STACK_SSH_USER", "admin")
    key = os.path.expanduser(os.environ.get("STACK_SSH_KEY", "~/.ssh/vgio"))
    err = ""
    for _ in range(tries):
        try:
            r = subprocess.run(["ssh", "-i", key, "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=yes",
                                "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
                                f"{user}@{host}", cmd], capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            err = "300 s 没有返回"
            continue
        if r.returncode == 0:
            return r.stdout
        err = r.stderr.strip()
    sys.exit(f"ssh {host} 失败(试了 {tries} 次):{err}")


def kv(s):
    return dict(re.findall(r"(\w+)=(\S+)", s))


def parse(lines):
    done, ended, caches, graphs = [], [], [], 0
    stale = thinking_cut = 0
    for l in lines:
        if l.startswith("[tensorfold] done "):
            d = kv(l)
            a, dr = (d.get("accepted", "0/0").split("/") + ["0"])[:2]
            done.append(dict(prompt=int(d["prompt"]), cached=int(d["cached"]), tokens=int(d["tokens"]),
                             thinking=d.get("thinking"), effort=d.get("effort"), finish=d.get("finish"),
                             rounds=int(d.get("rounds", 0)), acc=int(a), drafted=int(dr)))
        elif l.startswith("[tensorfold] ended "):
            d = kv(l)
            ended.append(dict(reason=d.get("reason"), prompt=int(d.get("prompt", 0)),
                              tokens=int(d.get("tokens", 0)), after=float(d.get("after", "0").rstrip("s"))))
        elif "prompt cache:" in l:
            m = re.search(r"(\d+) states, (\d+) MiB and (\d+) MiB spare of (\d+) MiB \(hits (\d+), misses (\d+), "
                          r"evicted (\d+), refused (\d+), failed (\d+)\)", l)
            if m:
                caches.append([int(x) for x in m.groups()])
        elif "destroyed for newer ones" in l:
            m = re.search(r"(\d+) destroyed for newer ones", l)
            graphs = max(graphs, int(m.group(1))) if m else graphs
        if "goes stale" in l:
            stale += 1
        if "reached max_tokens while still thinking" in l:
            thinking_cut += 1
    return done, ended, caches, graphs, stale, thinking_cut


def pct(a, b):
    return f"{a / b * 100:.0f}%" if b else "—"


def log_report(lines):
    done, ended, caches, graphs, stale, thinking_cut = parse(lines)
    probes = [r for r in done if r["prompt"] < PROBE_MAX_PROMPT]
    real = [r for r in done if r["prompt"] >= PROBE_MAX_PROMPT]
    gen = sum(r["tokens"] for r in real)
    print("## 日志(rank0 docker logs)\n")
    print(f"- 请求:真实 **{len(real)}**,网关探测 {len(probes)};真实请求共生成 {gen:,} token")
    eff = Counter(r["effort"] for r in real)
    efft = Counter()
    for r in real:
        efft[r["effort"]] += r["tokens"]
    print("- effort 分布(请求数 / 生成 token 占比):" +
          ",".join(f"`{k}` {v} / {pct(efft[k], gen)}" for k, v in eff.most_common()))
    think = Counter(r["thinking"] for r in real)
    print(f"- 思考开着的真实请求:{think.get('True', 0)} / {len(real)}")
    length = [r for r in real if r["finish"] == "length"]
    top = sorted((r["tokens"] for r in real), reverse=True)[:5]
    runaway = [r for r in real if r["tokens"] > RUNAWAY]
    print(f"- finish=length(真实):{len(length)};最长的 5 个回复:{top};> {RUNAWAY} token:{len(runaway)}"
          + ("(" + ";".join(f"prompt {r['prompt']} → {r['tokens']} token,接受 {r['acc']}/{r['drafted']}"
                            for r in runaway) + ")" if runaway else ""))
    print(f"- 'reached max_tokens while still thinking' 警告:{thinking_cut}(多数是 16 token 探测,思考开着)")
    rounds = sum(r["rounds"] for r in real)
    acc = sum(r["acc"] for r in real)
    dr = sum(r["drafted"] for r in real)
    if rounds:
        print(f"- 草稿:每轮 {gen / rounds:.2f} token,接受率 {pct(acc, dr)}")

    unc = lambda r: r["prompt"] - r["cached"]
    tot = sum(unc(r) for r in real)
    cold = [r for r in real if r["cached"] == 0 and r["prompt"] >= COLD_MIN]
    big = [r for r in real if r["cached"] > 0 and unc(r) >= BIG_RECOMPUTE]
    small = [r for r in real if r["cached"] > 0 and unc(r) < BIG_RECOMPUTE]
    print(f"\n- 未命中缓存、需要计算的 prompt token:{tot:,}(token 加权命中率 "
          f"{pct(sum(r['cached'] for r in real), sum(r['prompt'] for r in real))})")
    print(f"  - 冷 prefill(cached=0 且 ≥ {COLD_MIN}):{len(cold)} 个请求,{sum(unc(r) for r in cold):,} token"
          f"({pct(sum(unc(r) for r in cold), tot)})")
    # 大小扎堆(例如一批 12.6K–14K)多半是同一套系统提示开的新会话 —— prompt cache 留得住共享前缀才救得回来
    edges = [(8192, 16384), (16384, 32768), (32768, 65536), (65536, 131072), (131072, 1 << 30)]
    print("    大小分布:" + ",".join(f"{lo // 1024}K–{'' if hi >= 1 << 30 else str(hi // 1024) + 'K'} "
                                 f"{sum(lo <= r['prompt'] < hi for r in cold)}" for lo, hi in edges))
    print(f"  - 续接但重算 ≥ {BIG_RECOMPUTE}:{len(big)} 个,{sum(unc(r) for r in big):,} token"
          f"({pct(sum(unc(r) for r in big), tot)})")
    if small:
        print(f"  - 正常续接:{len(small)} 个,{sum(unc(r) for r in small):,} token({pct(sum(unc(r) for r in small), tot)}),"
              f"中位重算 {statistics.median(unc(r) for r in small):,.0f} token")

    left = [e for e in ended if e["reason"] == "client-left"]
    pleft = [e for e in left if e["prompt"] < PROBE_MAX_PROMPT and e["after"] >= PROBE_TIMEOUT_S]
    rleft = [e for e in left if e["prompt"] >= PROBE_MAX_PROMPT]
    print(f"\n- 客户端放弃(client-left):探测等满 ≥{PROBE_TIMEOUT_S}s 超时 **{len(pleft)}** 次"
          + (f"(最长 {max(e['after'] for e in pleft):.0f}s)" if pleft else "")
          + f";真实请求 {len(rleft)} 次" + ("(" + ";".join(f"prompt {e['prompt']} 等 {e['after']:.0f}s 产出 {e['tokens']}"
                                                         for e in rleft[:6]) + ")" if rleft else ""))
    if caches:
        f, l = caches[0], caches[-1]
        print(f"- prompt cache:{l[0]} 个状态,{l[1]} MiB / 预算 {l[3]} MiB(空余 {l[2]});窗口内 hits +{l[4] - f[4]},"
              f"misses +{l[5] - f[5]},evicted **+{l[6] - f[6]}**(累计 {l[6]}),failed 累计 {l[8]}")
    print(f"- kept state 因池位被挤掉('goes stale'):{stale} 次")
    print(f"- CUDA graph 淘汰累计 ≥ {graphs}(引擎按 2 的幂打印,是下限)")


def prom(expr, ctx):
    u = PROM + "?" + urllib.parse.urlencode({"query": expr})
    r = subprocess.run(["kubectl", "--context", ctx, "get", "--raw", u], capture_output=True, text=True)
    if r.returncode != 0:
        return float("nan")
    res = json.loads(r.stdout)["data"]["result"]
    return float(res[0]["value"][1]) if res else float("nan")


def prom_report(window, nodes, ctx):
    W = window
    inc = lambda m: f"sum(increase(tensorfold:{m}[{W}]))"
    ttft, n = prom(inc("time_to_first_token_seconds_sum"), ctx), prom(inc("time_to_first_token_seconds_count"), ctx)
    pre = prom(inc("request_prefill_time_seconds_sum"), ctx)
    q = lambda p: prom(f"histogram_quantile({p}, sum by (le)(increase(tensorfold:time_to_first_token_seconds_bucket[{W}])))", ctx)
    busy = prom(f"avg_over_time((sum(tensorfold:num_requests_running) > bool 0)[{W}:15s])", ctx)
    wait = prom(f"avg_over_time((sum(tensorfold:num_requests_waiting) > bool 0)[{W}:15s])", ctx)
    pt, pc = prom(inc("prompt_tokens_total"), ctx), prom(inc("prompt_tokens_cached_total"), ctx)
    # 引擎自己计时的速度:prefill = 未命中缓存的 token / prefill 用时;解码 = 生成 token / 解码用时(都是逐请求累加)
    gen, dec = prom(inc("generation_tokens_total"), ctx), prom(inc("request_decode_time_seconds_sum"), ctx)
    tpot_s, tpot_n = prom(inc("request_time_per_output_token_seconds_sum"), ctx), prom(inc("request_time_per_output_token_seconds_count"), ctx)
    speed = (f"- 引擎计时的速度:prefill {(pt - pc) / pre:,.0f} tok/s(未命中部分);单请求解码 {gen / dec:.1f} tok/s"
             f"(生成 token / 解码用时),1/平均 TPOT {tpot_n / tpot_s:.1f} tok/s" if pre and dec and tpot_s else "- 引擎计时的速度:无数据")
    print(f"\n## Prometheus(窗口 {W},含探测)\n")
    print(f"- 请求 {n:.0f};首字时间合计 {ttft:,.0f}s,其中 prefill {pre:,.0f}s → **排队约占 {pct(ttft - pre, ttft)}**")
    print(f"- 首字时间 均值 {ttft / n:.2f}s / p50 {q(0.5):.2f}s / p90 {q(0.9):.2f}s" if n else "- 首字时间:无请求")
    print(f"- 引擎有请求在跑的时间 {busy * 100:.0f}%,有请求在排队的时间 {wait * 100:.1f}%;token 加权命中率 {pct(pc, pt)}")
    print(speed)
    mem = []
    for ip in nodes:
        expr = 'min_over_time(node_memory_MemAvailable_bytes{instance=~"%s:.*"}[%s])' % (ip, W)
        mem.append(f"{ip} {prom(expr, ctx) / 2**30:.2f} GiB")
    print("- MemAvailable 窗口最低:" + ",".join(mem) + "(第一个是 S1)")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", help="docker logs --since 的时长,如 3h / 90m;不填 = 从容器本次启动算起")
    ap.add_argument("--log", help="分析这份存下来的 docker logs,而不是现场去取")
    ap.add_argument("--no-prom", action="store_true", help="不查 Prometheus")
    ap.add_argument("--kube-context", default=os.environ.get("PROM_KUBECTX", "k3s-homelab"))
    a = ap.parse_args()
    env = stack_env()
    head, ctr = env["STACK_HEAD"], env["STACK_CONTAINERS"].split()[0]
    started = ssh(head, f"docker inspect {ctr} --format '{{{{.State.StartedAt}}}}'").strip() if not a.log else "?"
    if a.log:
        lines = open(a.log, errors="replace").read().splitlines()
    else:
        lines = ssh(head, f"docker logs {'--since ' + a.since if a.since else ''} {ctr} 2>&1").splitlines()
    print(f"# dsv41 流量报告 —— 容器启动于 {started},日志窗口 {a.since or '自启动'}\n")
    log_report(lines)
    if not a.no_prom:
        window = a.since
        if not window and started != "?":
            import datetime as dt
            t0 = dt.datetime.fromisoformat(started.split(".")[0].replace("Z", "") + "+00:00")
            window = f"{int((dt.datetime.now(dt.timezone.utc) - t0).total_seconds() // 60)}m"
        if window:
            prom_report(window, env["STACK_GPU_NODES"].split(), a.kube_context)


if __name__ == "__main__":
    main()
