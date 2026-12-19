#!/usr/bin/env python3
"""文档组织规则检查器 —— 强制 docs/RULES.md 里的 R1–R8。

用法:
    python3 scripts/check-docs.py          # 检查，有违规则 exit 1
    python3 scripts/check-docs.py --list   # 列出规则覆盖情况
    python3 scripts/check-docs.py --health # 定期健康度体检（非阻断，永远 exit 0）

设计原则: **本脚本能查的，和 docs/RULES.md 写的规则必须一一对应。**
只用标准库，无外部依赖。
"""
from collections import defaultdict
from datetime import date
import pathlib
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SKIP_DIRS = {
    ".git",
    ".worktrees",
    ".venv",
    "venv",
    "__pycache__",
    ".code-review-graph",
    "node_modules",
}

# 带日期前缀的目录（R2）；其余为常青目录，文件名不得带日期或 -cn
DATED_DIRS = {"plans", "records"}
# 需要 README 完整索引的内容目录（R5）
INDEXED = ["reference", "runbooks", "decisions", "records", "plans"]
# R4 状态标记
STATUS_MARKERS = ["✅", "🚧", "📐", "⚠️", "❌"]

# ── R8 预算 ────────────────────────────────────────────────────────────────
INDEX_ROW_MAX = 300
ROOT_AGENTS_MAX_BYTES = 8000
SCOPED_AGENTS_MAX_BYTES = 3000

# --health 体检阈值（仅提示，不阻断）
HEALTH_PLAN_MAX_DAYS = 60
HEALTH_DOC_STALE_DAYS = 120
HEALTH_SUBDIR_README_KB = 12

DATE_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})-")
DATE_ANY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{8}")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
# 非 docs 文件里对本仓 docs/ 的路径引用（排除其他仓库路径如 homelab/docs/ 或上游仓库 docs/）
DOCS_REF = re.compile(r"(?<![\w~./-])docs/[A-Za-z0-9_./-]+\.md")
LAST_UPDATED = re.compile(r"Last updated:\s*(\d{4}-\d{2}-\d{2})")

violations = defaultdict(list)


def is_skipped(path):
    rel = path.relative_to(ROOT)
    return any(part in SKIP_DIRS for part in rel.parts)


def fail(rule, path, msg, line=None):
    loc = f"{path.relative_to(ROOT)}" + (f":{line}" if line else "")
    violations[rule].append(f"{loc}  {msg}")


def head(text, n=18):
    return "\n".join(text.splitlines()[:n])


def status_line(text):
    for i, ln in enumerate(text.splitlines()[:18], 1):
        if re.search(r"^\s*>?\s*(状态|Status|Deprecated)\s*[:：]", ln, re.I):
            return i, ln
    return None, None


def check_naming(md, rel):
    """R2 — plans/records 带 YYYY-MM-DD- 前缀；常青目录不带日期、不带 -cn；全小写 kebab-case。"""
    if md.name == "README.md" or len(rel.parts) == 1:
        return
    top = rel.parts[0]
    if top in DATED_DIRS:
        if not DATE_PREFIX.match(md.name):
            fail("R2", md, "缺 YYYY-MM-DD- 日期前缀")
    elif top:
        if DATE_ANY.search(md.name):
            fail("R2", md, "常青目录的文件名不应带日期——带日期通常说明它应进 plans/ 或 records/")
        if md.stem.endswith("-cn"):
            fail("R2", md, "常青目录文件名不再加 -cn 后缀")
    if md.name != md.name.lower():
        fail("R2", md, "文件名必须全小写")
    if "_" in md.stem:
        fail("R2", md, "用 kebab-case，不要下划线")


def check_h1(md, text):
    """R3 — H1 必须是文件首行。"""
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        fail("R3", md, "空文件")
    elif not lines[0].startswith("# "):
        fail("R3", md, f"H1 不在首行（首行是 {lines[0][:40]!r}）")


def check_frontmatter(md, rel, text):
    """R3 — 各目录文首必填字段（与 docs/RULES.md 一一对应）。"""
    if md.name == "README.md":
        return
    top = rel.parts[0] if len(rel.parts) > 1 else ""
    h = head(text)
    if top == "reference":
        if not re.search(r"Last updated:", h):
            fail("R3", md, "reference/ 必须有 `Last updated:`")
        if not re.search(r"Status:", h):
            fail("R3", md, "reference/ 必须有 `Status:`")
    elif top == "decisions":
        if not re.search(r"日期|Date", h, re.I):
            fail("R3", md, "ADR 必须有日期")
        if not re.search(r"^\s*>?\s*(状态|Status)\s*[:：]", h, re.I | re.M):
            fail("R3", md, "ADR 必须有状态")
    elif top == "plans":
        if not re.search(r"日期|Date", h, re.I):
            fail("R3", md, "plan 必须在文首写日期")
        if not re.search(r"状态|Status", h, re.I):
            fail("R3", md, "plan 必须在文首写状态")
        if not re.search(r"结论|目标|Goal|Summary|摘要", h, re.I):
            fail("R3", md, "plan 必须在文首写目标/结论")
    elif top == "runbooks":
        if not re.search(r"触发|Trigger|适用|目标|Goal|Purpose", text):
            fail("R3", md, "runbook 必须写明触发条件/目标")
        if not re.search(r"成功判定|验收|Success|验证", text, re.I):
            fail("R3", md, "runbook 必须写明验收/验证方式")
        if not re.search(r"回滚|Rollback|豁免", text, re.I):
            fail("R3", md, "runbook 必须写明回滚路径（恢复类注明豁免）")
    elif top == "records":
        if not re.search(r"日期|Date|时间", h, re.I):
            fail("R3", md, "record 必须在文首写日期/时间")
        if not re.search(r"影响|Impact|现象", text[:1500], re.I):
            fail("R3", md, "record 必须写明影响/现象")
        if not re.search(r"根因|Root Cause", text, re.I):
            fail("R3", md, "record 必须写明根因")


def check_status_enum(md, rel, text):
    """R4 — plans/decisions 状态行必须包含枚举标记。"""
    top = rel.parts[0] if len(rel.parts) > 1 else ""
    if top not in ("plans", "decisions") or md.name == "README.md":
        return
    ln, line = status_line(text)
    if line is None:
        return
    if not any(m in line for m in STATUS_MARKERS):
        fail("R4", md, f"状态行缺状态标记（{'/'.join(STATUS_MARKERS)}）: {line.strip()[:60]}", ln)


def check_indexes():
    """R5 — 每个内容目录 README 列出本目录全部文档，不含已不存在条目。"""
    for name in INDEXED:
        d = DOCS / name
        if not d.is_dir():
            fail("R5", d, "缺内容目录")
            continue
        idx = d / "README.md"
        if not idx.exists():
            fail("R5", d, "缺 README.md 索引")
            continue
        body = idx.read_text(encoding="utf-8")
        present = {f.name for f in d.glob("*.md")} - {"README.md"}
        for fname in sorted(present):
            if fname not in body:
                fail("R5", idx, f"未收录 {fname}")
        for target in MD_LINK.findall(body):
            t = target.split("#")[0]
            if not t or t.startswith(("http", "mailto:")) or "/" in t:
                continue
            if t.endswith(".md") and t not in present and t != "README.md":
                fail("R5", idx, f"索引指向已不存在的 {t}")


def check_index_rows():
    """R8 — 目录 README 表格行不得超过 INDEX_ROW_MAX 字符。"""
    for name in INDEXED:
        idx = DOCS / name / "README.md"
        if not idx.exists():
            continue
        check_table_row_budget(idx, f"{name}/README")


def check_table_row_budget(path, label):
    if not path.exists():
        return
    for i, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if ln.startswith("| ") and not ln.startswith("|---") and len(ln) > INDEX_ROW_MAX:
            fail(
                "R8",
                path,
                f"{label} 行 {len(ln)} 字符 > {INDEX_ROW_MAX}——一行只写要点与链接: {ln[:60]}…",
                i,
            )


def check_agents_budget():
    """R8 — 根 AGENTS.md ≤ 8000 B；局部 AGENTS.md ≤ 3000 B；根软链完整。"""
    root_agents = ROOT / "AGENTS.md"
    if not root_agents.exists() or root_agents.is_symlink():
        fail("R8", root_agents, "仓库根 AGENTS.md 必须是实体文件（其余入口软链到此）")
    else:
        n = len(root_agents.read_bytes())
        if n > ROOT_AGENTS_MAX_BYTES:
            fail(
                "R8",
                root_agents,
                f"{n} 字节 > 预算 {ROOT_AGENTS_MAX_BYTES}——把子树细节下沉到局部 AGENTS.md 或 docs/reference/",
            )

    for p in sorted(ROOT.rglob("AGENTS.md")):
        if p == root_agents or p.is_symlink() or is_skipped(p):
            continue
        n = len(p.read_bytes())
        if n > SCOPED_AGENTS_MAX_BYTES:
            fail("R8", p, f"局部 AGENTS.md {n} 字节 > 预算 {SCOPED_AGENTS_MAX_BYTES}——只放本子树硬约束与指针")

    for link_rel in ("CLAUDE.md", "QWEN.md", ".gemini.md", ".github/copilot-instructions.md"):
        lp = ROOT / link_rel
        if not lp.exists() or not lp.is_symlink() or lp.resolve() != root_agents.resolve():
            fail("R8", lp, "必须是指向仓库根 AGENTS.md 的软链")


def gh_slug(heading):
    h = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    h = re.sub(r"<[^>]+>", "", h).replace("`", "").replace("*", "")
    out = []
    for ch in h.strip().lower():
        cat = unicodedata.category(ch)
        if ch in " -" or cat[0] in "LMN" or cat == "Pc":
            out.append("-" if ch == " " else ch)
    return "".join(out)


_anchor_cache = {}


def anchors_in(path):
    key = path.resolve()
    if key not in _anchor_cache:
        seen, found, fence = defaultdict(int), set(), False
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("```"):
                fence = not fence
                continue
            if fence:
                continue
            m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
            if m:
                s = gh_slug(m.group(1))
                found.add(s if seen[s] == 0 else f"{s}-{seen[s]}")
                seen[s] += 1
            found.update(re.findall(r'<a\s+(?:id|name)="([^"]+)"', line))
        _anchor_cache[key] = found
    return _anchor_cache[key]


def check_links(md, text):
    """LINK / ANCHOR — 全仓 Markdown 相对链接与 #锚点必须可解析（跳过围栏代码块）。"""
    fence = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        for target in MD_LINK.findall(line):
            if target.startswith(("http", "mailto:")):
                continue
            path_part, _, anchor = target.partition("#")
            dest = md if not path_part else (md.parent / path_part).resolve()
            if path_part and not dest.exists():
                fail("LINK", md, f"死链 -> {target}", i)
                continue
            if anchor and dest.suffix == ".md" and dest.is_file():
                if unquote(anchor).lower() not in anchors_in(dest):
                    fail("ANCHOR", md, f"锚点不存在 -> {target}", i)


def check_readme_trees():
    """TREE — 非 docs README 里目录树画出的第一层子目录必须真实存在。"""
    entry = re.compile(r"^[├└]── ([^\s#]+)/")
    for p in sorted(ROOT.rglob("README.md")):
        rel = p.relative_to(ROOT)
        if rel.parts[0] == "docs" or is_skipped(p) or p.is_symlink():
            continue
        base, in_fence = None, False
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("```"):
                in_fence = not in_fence
                if not in_fence:
                    base = None
                continue
            if not in_fence:
                continue
            if base is None:
                root_line = line.strip()
                if root_line.endswith("/") and (ROOT / root_line).is_dir():
                    base = ROOT / root_line
                continue
            m = entry.match(line)
            if m and "<" not in m.group(1) and not (base / m.group(1)).is_dir():
                fail("TREE", p, f"目录树画了不存在的 {m.group(1)}/", i)


# ── MAKE 目标校验 ──────────────────────────────────────────────────────────
MAKE_EXEMPT = "make-ok:"
MAKE_HISTORY_DIRS = {"records", "decisions"}
MAKE_CMD = re.compile(r"(?:^|[\s`(;|&$])make\s+([a-z][a-z0-9-]*)")
MAKE_TARGET = re.compile(r"^([a-zA-Z0-9_.-]+(?:\s+[a-zA-Z0-9_.-]+)*)\s*:(?!=)")


def load_make_targets():
    targets = set()
    files = [ROOT / "Makefile", *sorted(ROOT.glob("stacks/*/Makefile.mk"))]
    for mf in files:
        if not mf.is_file():
            continue
        for line in mf.read_text(encoding="utf-8").splitlines():
            if not line or line[0] in " \t#." or line.startswith(("if", "else", "endif", "-", "export")):
                continue
            m = MAKE_TARGET.match(line)
            if m:
                for tok in m.group(1).split():
                    if not tok.startswith("$"):
                        targets.add(tok)
    return targets


def code_spans(text):
    fence = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            yield i, line, line
        else:
            for span in re.findall(r"`([^`\n]+)`", line):
                yield i, span, line


def check_make_refs(targets):
    for md in sorted(ROOT.rglob("*.md")):
        if md.is_symlink() or is_skipped(md):
            continue
        rel = md.relative_to(ROOT)
        if rel.parts[0] == "docs":
            if len(rel.parts) > 1 and rel.parts[1] in MAKE_HISTORY_DIRS:
                continue
            if md.name == "CHANGELOG.md":
                continue
        if rel.parts[0] == "benchmarks" and len(rel.parts) > 2:
            continue  # 历史压测报告允许引用旧时代 make 动词
        if rel.parts[0] == "stacks" and md.name in ("notes.md", "runbook-cn.md"):
            continue  # 历史栈笔记/旧栈手册保留当时命令记录
        for i, code, full in code_spans(md.read_text(encoding="utf-8")):
            if MAKE_EXEMPT in full:
                continue
            if code is full and "#" in code:
                code = re.split(r"(?:^|\s)#", code, maxsplit=1)[0]
            for m in MAKE_CMD.finditer(code):
                tgt = m.group(1)
                nxt = code[m.end(1) : m.end(1) + 1]
                if nxt in ("*", "<", "{", "…", "[", "/"):
                    continue
                if tgt not in targets:
                    fail("MAKE", md, f"`make {tgt}` 不存在于 Makefile 或 stacks/*/Makefile.mk（特例写 `{MAKE_EXEMPT} 理由`）", i)


def check_external_refs():
    """LINK — 非 docs 文件对本仓 docs/*.md 的引用必须存在。"""
    exts = {".md", ".yaml", ".yml", ".sh", ".py", ".env", ".mk"}
    self_path = pathlib.Path(__file__).resolve()
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.is_symlink() or is_skipped(p):
            continue
        if p.resolve() == self_path:
            continue
        rel = p.relative_to(ROOT)
        if rel.parts[0] == "docs":
            continue
        if p.suffix not in exts and p.name != "Makefile":
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for m in DOCS_REF.findall(line):
                prefix = line.split(m)[0][-80:]
                if "://" in prefix or "上游" in prefix or "homelab" in prefix.lower():
                    continue
                if not (ROOT / m).exists():
                    fail("LINK", p, f"引用了不存在的 {m}", i)


def check_reconciliations():
    """SYNC — scripts/ ↔ scripts/README.md 与 benchmarks/ ↔ benchmarks/README.md 机械对账。"""
    scripts_dir = ROOT / "scripts"
    scripts_readme = scripts_dir / "README.md"
    if scripts_dir.is_dir() and scripts_readme.exists():
        body = scripts_readme.read_text(encoding="utf-8")
        live = {p.name for p in scripts_dir.iterdir() if p.is_file() and p.suffix in (".py", ".sh")}
        for name in sorted(live):
            if name not in body:
                fail("SYNC", scripts_readme, f"未收录脚本 `{name}`")

    bench_dir = ROOT / "benchmarks"
    bench_readme = bench_dir / "README.md"
    if bench_dir.is_dir() and bench_readme.exists():
        body = bench_readme.read_text(encoding="utf-8")
        live_dirs = {p.name for p in bench_dir.iterdir() if p.is_dir() and not p.name.startswith(".")}
        for name in sorted(live_dirs):
            if name not in body:
                fail("SYNC", bench_readme, f"未收录压测目录 `{name}`")


def git(*args):
    try:
        r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def patch_has_content_change(patch):
    changed = [l for l in patch.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    return any(not LAST_UPDATED.search(l) for l in changed)


def last_content_commit(rel, limit=10):
    log = git("log", f"-{limit}", "--follow", "--format=%H %as", "--", rel)
    if not log:
        return None
    for line in log.splitlines():
        sha, _, dt = line.partition(" ")
        patch = git("show", "--format=", "--unified=0", sha, "--", rel)
        if patch is None:
            return dt.strip()
        if patch_has_content_change(patch):
            return dt.strip()
    return None


def check_last_updated():
    """R3 时效 — Last updated 不得早于最后一次内容提交，工作区有未提交内容改动时须为当天。"""
    if git("rev-parse", "--git-dir") is None:
        return
    shallow = (git("rev-parse", "--is-shallow-repository") or "").strip() == "true"
    today = date.today().isoformat()
    for md in sorted(DOCS.rglob("*.md")):
        m = LAST_UPDATED.search(head(md.read_text(encoding="utf-8"), 12))
        if not m:
            continue
        rel = md.relative_to(ROOT).as_posix()
        wt_patch = git("diff", "HEAD", "--unified=0", "--", rel)
        if wt_patch and patch_has_content_change(wt_patch) and m.group(1) < today:
            fail("STAMP", md, f"Last updated 写 {m.group(1)}，但工作区有未提交内容改动——顺手改成 {today}")
            continue
        if shallow:
            continue
        actual = last_content_commit(rel)
        if actual and m.group(1) < actual:
            fail("STAMP", md, f"Last updated 写 {m.group(1)}，但内容最后一次提交是 {actual}——改内容须同步改日期")


def run_health():
    """定期文档健康度报告（非阻断，永远 exit 0）。"""
    today = date.today()
    print(f"=== DGX Spark 文档健康度报告（{today.isoformat()}）===\n")

    old_plans = []
    for p in sorted((DOCS / "plans").glob("*.md")):
        if p.name == "README.md":
            continue
        m = DATE_PREFIX.match(p.name)
        age = (today - date.fromisoformat(m.group(1))).days if m else 0
        _, st = status_line(p.read_text(encoding="utf-8"))
        st_s = st.strip()[:70] if st else ""
        if age >= HEALTH_PLAN_MAX_DAYS or "🚧" in st_s:
            old_plans.append((age, p.name, st_s))
    print(f"1. 在办 / 超 {HEALTH_PLAN_MAX_DAYS} 天未结项的 plans（{len(old_plans)} 份）：")
    for age, name, st_s in sorted(old_plans, reverse=True):
        print(f"   [{age:3d}d] docs/plans/{name}  {st_s}")

    roadmap = DOCS / "ROADMAP.md"
    pending_re = []
    if roadmap.exists():
        for i, ln in enumerate(roadmap.read_text(encoding="utf-8").splitlines(), 1):
            if ("⏳" in ln or "⏸" in ln) and ln.startswith("|"):
                pending_re.append((i, ln.strip()[:120]))
    print(f"\n2. ROADMAP 挂起待重评 / 暂缓项（{len(pending_re)} 项）：")
    for i, ln in pending_re:
        print(f"   docs/ROADMAP.md:{i}  {ln}")

    stale = []
    for folder in ("reference", "runbooks"):
        for p in sorted((DOCS / folder).glob("*.md")):
            if p.name == "README.md":
                continue
            m = LAST_UPDATED.search(head(p.read_text(encoding="utf-8"), 12))
            if m:
                age = (today - date.fromisoformat(m.group(1))).days
                if age >= HEALTH_DOC_STALE_DAYS:
                    stale.append((age, p.relative_to(ROOT).as_posix(), m.group(1)))
    print(f"\n3. 超过 {HEALTH_DOC_STALE_DAYS} 天未更新的 reference / runbooks（{len(stale)} 篇）：")
    for age, rel, dt in sorted(stale, reverse=True):
        print(f"   [{age:3d}d] {rel}  (Last updated: {dt})")

    big_readmes = []
    for p in sorted(ROOT.rglob("README.md")):
        if p.is_symlink() or is_skipped(p):
            continue
        rel = p.relative_to(ROOT)
        if rel.parts[0] in ("docs", "benchmarks"):
            continue
        kb = p.stat().st_size / 1024
        if kb >= HEALTH_SUBDIR_README_KB:
            big_readmes.append((kb, rel.as_posix()))
    print(f"\n4. 超过 {HEALTH_SUBDIR_README_KB} KB 的非 docs README（{len(big_readmes)} 份）：")
    for kb, rel in sorted(big_readmes, reverse=True):
        print(f"   [{kb:5.1f} KB] {rel}")

    print("\n提示：--health 只作定期盘点提示，不阻断退出码。")
    return 0


RULES_COVERED = [
    ("R2", "命名（plans/records 带日期；常青不带日期、不带 -cn；小写 kebab-case）", "✅ 自动"),
    ("R3", "H1 在首行 + 各目录文首必填字段 + Last updated 时效", "✅ 自动"),
    ("R4", "plans/decisions 状态带枚举标记", "✅ 自动"),
    ("R5", "5 个内容目录 README 索引双向完整", "✅ 自动"),
    ("R8", f"索引/ROADMAP/CHANGELOG 行 ≤{INDEX_ROW_MAX} 字 + 根 AGENTS ≤{ROOT_AGENTS_MAX_BYTES} B + 局部 AGENTS ≤{SCOPED_AGENTS_MAX_BYTES} B + 根软链", "✅ 自动"),
    ("SYNC", "scripts/*.{py,sh} ↔ scripts/README.md · benchmarks/*/ ↔ benchmarks/README.md", "✅ 自动"),
    ("LINK", "全仓 Markdown 相对链接与 #锚点 + 非 docs 文件对 docs/ 的引用", "✅ 自动"),
    ("MAKE", "现状文档与 README 中写成代码的 `make <target>` 真实存在", "✅ 自动"),
    ("TREE", "非 docs README 的目录树只画真实存在的子目录", "✅ 自动"),
    ("R1", "目录归属与跨栈/单栈边界（跨栈进 docs/，单栈留 stacks/<id>/）", "⚠️ 需人判断"),
    ("R6", "唯一真相源（除 stack-table.py 与 SYNC 对账外）", "⚠️ 需人判断"),
    ("R7", "命令带完整执行上下文", "⚠️ 需人判断"),
]


def main():
    if "--list" in sys.argv:
        print("规则覆盖情况:\n")
        for rid, desc, cov in RULES_COVERED:
            print(f"  {cov}  {rid:5} {desc}")
        print("\n⚠️ 标记的三条是判断题，脚本查不了；定期盘点跑 `make docs-health`。")
        return 0
    if "--health" in sys.argv:
        return run_health()

    for md in sorted(DOCS.rglob("*.md")):
        rel = md.relative_to(DOCS)
        text = md.read_text(encoding="utf-8")
        check_naming(md, rel)
        check_h1(md, text)
        check_frontmatter(md, rel, text)
        check_status_enum(md, rel, text)

    for md in sorted(ROOT.rglob("*.md")):
        if md.is_symlink() or is_skipped(md):
            continue
        check_links(md, md.read_text(encoding="utf-8"))

    check_indexes()
    check_index_rows()
    check_table_row_budget(DOCS / "CHANGELOG.md", "CHANGELOG")
    check_table_row_budget(DOCS / "ROADMAP.md", "ROADMAP")
    check_agents_budget()
    check_readme_trees()
    check_external_refs()
    check_make_refs(load_make_targets())
    check_reconciliations()
    check_last_updated()

    total = sum(len(v) for v in violations.values())
    n_docs = len(list(DOCS.rglob("*.md")))
    if not total:
        print(f"✅ {n_docs} 篇 docs 文档 + 全仓链接/目标/对账，0 违规")
        print("   注意：结构合规 ≠ 内容正确。集群实态与吞吐仍须实测。")
        return 0

    print(f"❌ {n_docs} 篇文档，{total} 项违规\n")
    for rule in sorted(violations):
        print(f"[{rule}]")
        for v in violations[rule]:
            print(f"  {v}")
        print()
    print("规则全文见 docs/RULES.md。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
