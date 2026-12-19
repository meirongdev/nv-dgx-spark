#!/usr/bin/env python3
"""4-concurrent thinking-on A/B: reasoning_effort high vs max. stream:false, tok/s = completion_tokens / wall."""
import json, sys, time, threading, urllib.request

URL = "http://127.0.0.1:8000"
PROMPTS = [
    "A bag has 5 red, 4 blue and 3 green balls. You draw 4 balls without replacement. What is the probability that all three colors appear among the 4 balls? Give the exact fraction.",
    "Write a Python function that merges overlapping intervals given as a list of [start, end] pairs (unsorted, may contain duplicates and touching intervals like [1,2],[2,3]). Explain the edge cases and give the final code.",
    "Five people A, B, C, D, E sit in a row. A is not at either end. B sits immediately to the right of C. D is not next to E. How many seating arrangements satisfy all constraints? Show the count.",
    "A train leaves city X at 9:00 at 80 km/h. Another leaves city Y, 400 km away, at 10:00 toward X at 120 km/h. A bird starts at X at 9:00 flying at 150 km/h back and forth between the trains until they meet. How far does the bird fly?",
]

def get(path):
    with urllib.request.urlopen(URL + path, timeout=30) as r:
        return json.load(r)

def chat(model, prompt, effort, out, i):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 16384, "reasoning_effort": effort}
    req = urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=1800) as r:
            d = json.load(r)
        wall = time.time() - t0
        u = d["usage"]
        rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
        out[i] = {"ok": True, "wall": wall, "completion": u["completion_tokens"], "reasoning": rt,
                  "finish": d["choices"][0].get("finish_reason"),
                  "answer_chars": len(d["choices"][0]["message"].get("content") or "")}
    except Exception as e:
        out[i] = {"ok": False, "wall": time.time() - t0, "error": str(e)[:200]}

def batch(model, effort):
    out = [None] * 4
    th = [threading.Thread(target=chat, args=(model, p, effort, out, i)) for i, p in enumerate(PROMPTS)]
    t0 = time.time()
    for t in th: t.start()
    for t in th: t.join()
    bw = time.time() - t0
    tok = sum(o.get("completion", 0) for o in out if o["ok"])
    return {"effort": effort, "batch_wall": bw, "total_tokens": tok, "agg_tok_s": tok / bw, "reqs": out}

def main():
    ids = [m["id"] for m in get("/v1/models")["data"]]
    model = ids[0]
    assert model == "DeepSeek-V4.1-Flash-1214", ids
    order = sys.argv[1].split(",") if len(sys.argv) > 1 else ["high", "max", "high", "max"]
    res = []
    for e in order:
        r = batch(model, e)
        res.append(r)
        per = [f'{o["completion"]}tok/{o["wall"]:.0f}s={o["completion"]/o["wall"]:.1f}' if o["ok"] else "ERR" for o in r["reqs"]]
        print(f'{time.strftime("%T")} effort={e:4s} batch {r["batch_wall"]:.0f}s agg {r["agg_tok_s"]:.1f} tok/s | ' + " ".join(per), flush=True)
    json.dump(res, open("/home/admin/effort-c4-20261219.json", "w"), indent=1)
    print("DONE")

main()
