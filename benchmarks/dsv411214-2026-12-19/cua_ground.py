#!/usr/bin/env python3
"""Quick GUI-grounding smoke test: synthetic 1280x800 app screenshot, model must call click(x, y).
Hit = point inside the target box (+4 px). Also scores a 0-1000 normalized reading, in case the model uses it."""
import base64, io, json, re, sys, time, threading, urllib.request
from PIL import Image, ImageDraw, ImageFont

URL = "http://127.0.0.1:8000"
W, H = 1280, 800
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
f13, f15, fb15 = ImageFont.truetype(F, 13), ImageFont.truetype(F, 15), ImageFont.truetype(FB, 15)

img = Image.new("RGB", (W, H), (245, 246, 248))
d = ImageDraw.Draw(img)
boxes = {}

def box(name, xy, fill, outline=(170, 170, 170), text=None, font=f13, tcol=(30, 30, 30), r=4):
    d.rounded_rectangle(xy, r, fill=fill, outline=outline)
    if text:
        x0, y0, x1, y1 = xy
        tw, th = d.textbbox((0, 0), text, font=font)[2:]
        d.text((x0 + (x1 - x0 - tw) / 2, y0 + (y1 - y0 - th) / 2 - 1), text, font=font, fill=tcol)
    if name:
        boxes[name] = xy

# window chrome + menu bar
d.rectangle((0, 0, W, 28), fill=(228, 230, 234))
for i, m in enumerate(["File", "Edit", "View", "Help"]):
    box(f"menu_{m}", (8 + i * 56, 4, 56 + i * 56, 24), (228, 230, 234), outline=(228, 230, 234), text=m)
box("close", (1252, 6, 1270, 22), (228, 230, 234), outline=(228, 230, 234), text="×", font=f15)
# toolbar
d.rectangle((0, 28, W, 80), fill=(236, 238, 241))
for i, t in enumerate(["New", "Open", "Save", "Print", "Undo"]):
    box(f"tb_{t}", (12 + i * 84, 38, 88 + i * 84, 70), (255, 255, 255), text=t)
box("search", (930, 40, 1240, 68), (255, 255, 255), text="Search messages…", tcol=(150, 150, 150))
# sidebar
d.rectangle((0, 80, 220, H), fill=(232, 235, 240))
for i, s in enumerate(["Inbox", "Drafts", "Sent", "Archive", "Trash"]):
    box(f"side_{s}", (10, 100 + i * 44, 210, 134 + i * 44), (232, 235, 240), outline=(232, 235, 240), text=s)
# form
d.text((270, 110), "Account settings", font=fb15, fill=(20, 20, 20))
for i, lab in enumerate(["Name", "Email", "Phone"]):
    y = 160 + i * 64
    d.text((270, y), lab, font=f13, fill=(60, 60, 60))
    box(f"field_{lab}", (270, y + 20, 760, y + 50), (255, 255, 255))
d.text((270, 352), "Country", font=f13, fill=(60, 60, 60))
box("country", (270, 372, 520, 402), (255, 255, 255), text="United States        ▾")
box("checkbox", (270, 430, 288, 448), (255, 255, 255), outline=(120, 120, 120), r=2)
d.text((298, 431), "Subscribe to newsletter", font=f13, fill=(40, 40, 40))
box("btn_cancel", (270, 500, 380, 536), (255, 255, 255), text="Cancel")
box("btn_save", (396, 500, 536, 536), (37, 99, 235), outline=(37, 99, 235), text="Save Changes", tcol=(255, 255, 255))
box("btn_delete", (1060, 700, 1240, 736), (220, 38, 38), outline=(220, 38, 38), text="Delete Account", tcol=(255, 255, 255))

TASKS = [
    ("menu_File", "Open the File menu."),
    ("tb_Print", "Click the toolbar button that prints the document."),
    ("tb_Undo", "Click Undo in the toolbar."),
    ("side_Archive", "Open the Archive folder in the left sidebar."),
    ("side_Trash", "Open the Trash folder."),
    ("field_Email", "Click into the Email input field."),
    ("checkbox", "Tick the newsletter subscription checkbox."),
    ("country", "Open the Country dropdown."),
    ("btn_save", "Click the button that saves the account form (not the toolbar Save)."),
    ("btn_delete", "Click the red button that deletes the account."),
    ("search", "Click the search box."),
    ("close", "Close the window with the small x in the top-right corner."),
]

buf = io.BytesIO(); img.save(buf, "PNG"); img.save("/home/admin/cua-ground.png")
URI = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
TOOL = [{"type": "function", "function": {"name": "click", "description": "Left-click at a screen position.",
         "parameters": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}},
                        "required": ["x", "y"]}}}]

def inside(b, x, y, pad=4):
    return b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad

def ask(model, key, instr, out, i):
    body = {"model": model, "max_tokens": 4096, "tools": TOOL, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": URI}},
        {"type": "text", "text": f"This is a {W}x{H} pixel screenshot. Pixel coordinates, origin top-left. "
                                 f"Task: {instr} Call the click tool once with the exact target position."}]}]}
    req = urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            dj = json.load(r)
        msg = dj["choices"][0]["message"]
        x = y = None; via = "none"
        if msg.get("tool_calls"):
            a = json.loads(msg["tool_calls"][0]["function"]["arguments"]); x, y = int(a["x"]), int(a["y"]); via = "tool"
        else:
            m = re.search(r"(\d+)\D+(\d+)", msg.get("content") or "")
            if m: x, y = int(m.group(1)), int(m.group(2)); via = "text"
        b = boxes[key]
        px = x is not None and inside(b, x, y)
        nx = x is not None and inside(b, x * W / 1000, y * H / 1000)
        out[i] = {"key": key, "x": x, "y": y, "via": via, "hit_px": px, "hit_norm1000": nx, "box": b,
                  "tok": dj["usage"]["completion_tokens"], "wall": round(time.time() - t0, 1)}
    except Exception as e:
        out[i] = {"key": key, "error": str(e)[:200], "wall": round(time.time() - t0, 1)}

def main():
    model = json.load(urllib.request.urlopen(URL + "/v1/models", timeout=30))["data"][0]["id"]
    assert model == "DeepSeek-V4.1-Flash-1214", model
    out = [None] * len(TASKS)
    for s in range(0, len(TASKS), 2):  # 2 at a time, light load on production
        th = [threading.Thread(target=ask, args=(model, k, t, out, s + j)) for j, (k, t) in enumerate(TASKS[s:s + 2])]
        for t in th: t.start()
        for t in th: t.join()
    for o in out:
        print(json.dumps(o), flush=True)
    print(f'SUMMARY px_hits {sum(o.get("hit_px", False) for o in out)}/{len(out)}  '
          f'norm1000_hits {sum(o.get("hit_norm1000", False) for o in out)}/{len(out)}  '
          f'tool_calls {sum(o.get("via") == "tool" for o in out)}/{len(out)}')
    json.dump(out, open("/home/admin/cua-ground-20261219.json", "w"), indent=1)
    print("DONE")

main()
