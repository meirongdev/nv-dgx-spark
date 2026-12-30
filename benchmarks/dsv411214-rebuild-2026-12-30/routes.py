#!/usr/bin/env python3
"""三条 API 路由各发一段「历史思考以循环结尾」的带工具对话，再发低 temperature 的请求；从引擎日志看折叠和改温度是否生效（在 S1 上跑）。"""
import json, os, re, subprocess, time, urllib.request
MODEL, C, B = os.environ["MODEL"], os.environ["CONTAINER"], f"http://127.0.0.1:{os.environ.get('PORT', '8000')}"
assert json.load(urllib.request.urlopen(B + "/v1/models", timeout=10))["data"][0]["id"] == MODEL
LOOP = "I should read the file first. " + "Wait, let me check the reserve function again before I decide what to change in it. " * 40
P = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}
CHAT_TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "Read a file", "parameters": P}}]
def chat(**kw):
    m = [{"role": "user", "content": "What does a.txt say?"}, {"role": "assistant", "content": "", "reasoning_content": LOOP, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\":\"a.txt\"}"}}]},
         {"role": "tool", "tool_call_id": "c1", "content": "hello"}]
    return "/v1/chat/completions", {"model": MODEL, "max_tokens": 16, "messages": m, "tools": CHAT_TOOLS, **kw}
def anthropic():
    m = [{"role": "user", "content": "What does a.txt say?"}, {"role": "assistant", "content": [{"type": "thinking", "thinking": LOOP, "signature": ""}, {"type": "tool_use", "id": "c1", "name": "read_file", "input": {"path": "a.txt"}}]},
         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "hello"}]}]
    return "/v1/messages", {"model": MODEL, "max_tokens": 16, "thinking": {"type": "adaptive"}, "messages": m, "tools": [{"name": "read_file", "description": "Read a file", "input_schema": P}]}
def responses():
    i = [{"role": "user", "content": "What does a.txt say?"}, {"type": "reasoning", "id": "rs_1", "summary": [], "content": [{"type": "reasoning_text", "text": LOOP}]},
         {"type": "function_call", "call_id": "c1", "name": "read_file", "arguments": "{\"path\":\"a.txt\"}"}, {"type": "function_call_output", "call_id": "c1", "output": "hello"}]
    return "/v1/responses", {"model": MODEL, "max_output_tokens": 16, "input": i, "tools": [{"type": "function", "name": "read_file", "description": "Read a file", "parameters": P}]}
OFF = {"chat_template_kwargs": {"enable_thinking": False}}
for name, (path, body) in {"chat": chat(), "chat，关思考": chat(**OFF), "anthropic": anthropic(), "responses": responses(), "chat T=0.2": chat(temperature=0.2), "chat T=0.2，关思考": chat(temperature=0.2, **OFF), "chat T=1.0": chat(temperature=1.0)}.items():
    time.sleep(1.5); t = time.time() - .2   # 和上一条的日志隔开
    try: r = json.load(urllib.request.urlopen(urllib.request.Request(B + path, json.dumps(body).encode(), {"Content-Type": "application/json", "anthropic-version": "2023-06-01"}), timeout=120)); u = r["usage"]
    except urllib.error.HTTPError as e: print(name, "HTTP", e.code, e.read()[:200]); continue
    time.sleep(.3); o = subprocess.run(["docker", "logs", "--since", f"{t:.3f}", C], capture_output=True, text=True); o = o.stdout + o.stderr
    print(f"{name:20s} prompt {u.get('prompt_tokens', u.get('input_tokens'))} token | " + (" | ".join(m[0] for m in re.finditer(r"(turns=\d+ bytes=\d+|asked=\S+ used=\S+)", o)) or "没有折叠，没有改温度"))
