#!/usr/bin/env python3
"""逐轮增长的带工具对话：第 2 轮的思考以循环结尾，后面都正常。看折叠之后各轮还命中多少前缀缓存（在 S1 上跑）。"""
import json, os, re, subprocess, sys, time, urllib.request
MODEL, C, B = os.environ["MODEL"], os.environ["CONTAINER"], f"http://127.0.0.1:{os.environ.get('PORT', '8000')}"
assert json.load(urllib.request.urlopen(B + "/v1/models", timeout=10))["data"][0]["id"] == MODEL
TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "Read a file", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]
def run(tag, looped):
    text = lambda k: "\n".join(f"{tag} {k}.{i}: value_{(i * 7919 + k * 31) % 100003} = compute({i}, {(i * i + k) % 977})" for i in range(330))
    m = [{"role": "user", "content": f"[{tag}-{time.time():.0f}] Read the files one by one and summarise them at the end."}]
    for k in range(6):
        think = f"I need file {k} next. " + ("Wait, let me check the reserve function again before I decide what to change in it. " * 60 if looped and k == 2 else "It continues the table of the file before.")
        m += [{"role": "assistant", "content": "", "reasoning_content": think, "tool_calls": [{"id": f"c{k}", "type": "function", "function": {"name": "read_file", "arguments": json.dumps({"path": f"f{k}.txt"})}}]},
              {"role": "tool", "tool_call_id": f"c{k}", "content": text(k)}]
        r = json.load(urllib.request.urlopen(urllib.request.Request(B + "/v1/chat/completions", json.dumps({"model": MODEL, "max_tokens": 8, "messages": m, "tools": TOOLS}).encode(), {"Content-Type": "application/json"}), timeout=120))
        time.sleep(.3); o = subprocess.run(["docker", "logs", "--since", "60s", C], capture_output=True, text=True); o = o.stdout + o.stderr
        d = dict(re.findall(r"(\S+?)=(\S+)", re.search(rf"done {r['id']} (.*)", o)[1])); f = re.search(rf"fold {r['id']} (.*)", o)
        prev = run.prev if k else 0; run.prev = int(d["prompt"])
        print(f"{tag:7s} turn {k}: prompt {d['prompt']:>6s} cached {d['cached']:>6s}  recomputed {int(d['prompt']) - int(d['cached']):>5d}, new since the turn before {int(d['prompt']) - prev:>5d}  ttft {d['ttft']} s  {f[1] if f else ''}", flush=True)
run("plain", False); run("looped", True)
