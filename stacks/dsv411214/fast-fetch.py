#!/usr/bin/env python3
"""Fast resumable multi-connection Range downloader for DeepSeek-V4.1-Flash-1214 weights from ModelScope.

Verifies every LFS file against HF weights-manifest.json (exact size + SHA-256) and every small file
against HF git blob SHA-1. Uses POSIX_FADV_DONTNEED to avoid bloating Linux page cache on serving nodes.
"""
import argparse
import hashlib
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHUNK_SIZE = 32 << 20  # 32 MiB
UA = "dsv411214-fast-fetch/1.0"


def git_oid(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def verify_sha256(path: str, want_size: int, want_sha: str) -> tuple[bool, str]:
    if not os.path.isfile(path):
        return False, "missing"
    sz = os.path.getsize(path)
    if sz != want_size:
        return False, f"size {sz} != {want_size}"
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        fd = fh.fileno()
        off = 0
        for buf in iter(lambda: fh.read(64 << 20), b""):
            h.update(buf)
            try:
                os.posix_fadvise(fd, off, len(buf), os.POSIX_FADV_DONTNEED)
            except OSError:
                pass
            off += len(buf)
    got = h.hexdigest()
    if got != want_sha:
        return False, f"sha256 {got[:16]} != {want_sha[:16]}"
    return True, "ok"


def download_file_ranged(repo: str, name: str, size: int, want_sha: str, stage: str, dst: str, conns: int):
    url = f"https://modelscope.cn/models/{repo}/resolve/master/{urllib.parse.quote(name)}"
    part = os.path.join(stage, ".parts", name + ".part")
    done_file = os.path.join(stage, ".parts", name + ".done")
    os.makedirs(os.path.dirname(part), exist_ok=True)

    # Small LFS (< 64 MiB): single stream
    n_chunks = max(1, (size + CHUNK_SIZE - 1) // CHUNK_SIZE)
    done = set()
    if os.path.isfile(part) and os.path.getsize(part) == size and os.path.isfile(done_file):
        for line in open(done_file):
            line = line.strip()
            if line.isdigit():
                done.add(int(line))
    else:
        with open(part, "wb") as fh:
            fh.truncate(size)
        if os.path.exists(done_file):
            os.remove(done_file)

    todo = [i for i in range(n_chunks) if i not in done]
    if not todo:
        ok, msg = verify_sha256(part, size, want_sha)
        if ok:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(part, dst)
            if os.path.exists(done_file):
                os.remove(done_file)
            return True
        print(f"  [!] {name} part failed verify ({msg}), re-downloading", flush=True)
        os.remove(part)
        if os.path.exists(done_file):
            os.remove(done_file)
        return download_file_ranged(repo, name, size, want_sha, stage, dst, conns)

    fd = os.open(part, os.O_RDWR)
    lock = threading.Lock()
    bytes_done = len(done) * CHUNK_SIZE
    bytes_new = 0
    t0 = time.monotonic()
    last_log = t0

    def fetch_chunk(idx: int):
        nonlocal bytes_new, last_log
        start = idx * CHUNK_SIZE
        end = min(size, start + CHUNK_SIZE) - 1
        want_len = end - start + 1
        for attempt in range(1, 25):
            try:
                req = urllib.request.Request(
                    url, headers={"Range": f"bytes={start}-{end}", "User-Agent": UA}
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    buf = bytearray()
                    while len(buf) < want_len:
                        piece = resp.read(min(1 << 20, want_len - len(buf)))
                        if not piece:
                            break
                        buf.extend(piece)
                if len(buf) != want_len:
                    raise IOError(f"short read {len(buf)} != {want_len}")
                os.pwrite(fd, buf, start)
                try:
                    os.posix_fadvise(fd, start, want_len, os.POSIX_FADV_DONTNEED)
                except OSError:
                    pass
                with lock:
                    with open(done_file, "a") as df:
                        df.write(f"{idx}\n")
                    bytes_new += want_len
                    now = time.monotonic()
                    if now - last_log >= 15.0:
                        spd = bytes_new / max(now - t0, 0.001) / 1e6
                        tot_done = min(size, bytes_done + bytes_new)
                        pct = 100.0 * tot_done / size
                        print(
                            f"  [{name}] {pct:5.1f}% ({tot_done/1e9:.2f}/{size/1e9:.2f} GB) @ {spd:.1f} MB/s",
                            flush=True,
                        )
                        last_log = now
                return True
            except Exception as e:
                if attempt in (1, 5, 15, 24):
                    print(f"  [retry {attempt}/24] {name} chunk {idx}: {e}", flush=True)
                time.sleep(min(2 * attempt, 15))
        raise RuntimeError(f"{name} chunk {idx} failed after 24 attempts")

    try:
        workers = min(conns, len(todo))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(fetch_chunk, i) for i in todo]
            for f in as_completed(futs):
                f.result()
    finally:
        os.close(fd)

    dt = time.monotonic() - t0
    spd = bytes_new / max(dt, 0.001) / 1e6
    ok, msg = verify_sha256(part, size, want_sha)
    if not ok:
        raise RuntimeError(f"{name} SHA-256 verification failed: {msg}")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.replace(part, dst)
    if os.path.exists(done_file):
        os.remove(done_file)
    print(f"  [OK] {name} ({size/1e9:.2f} GB, avg {spd:.1f} MB/s, SHA-256 verified)", flush=True)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="/home/admin/dsv411214-weights-manifest.json")
    ap.add_argument("--model-dir", default="/home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw")
    ap.add_argument("--hf-hub", default="/home/admin/.cache/huggingface/hub")
    ap.add_argument("--staging", default="/home/admin/.cache/dsv411214-staging")
    ap.add_argument("--conns", type=int, default=16)
    ap.add_argument("--only", nargs="+", default=["model", "engram"])
    args = ap.parse_args()

    manifest = json.load(open(args.manifest))
    t_all = time.monotonic()

    for key in args.only:
        d = manifest[key]
        repo, rev = d["repo"], d["revision"]
        if key == "model":
            snap = args.model_dir
            os.makedirs(snap, exist_ok=True)
        else:
            cache = os.path.join(args.hf_hub, "models--" + repo.replace("/", "--"))
            snap = os.path.join(cache, "snapshots", rev)
            os.makedirs(snap, exist_ok=True)
            os.makedirs(os.path.join(cache, "refs"), exist_ok=True)
            open(os.path.join(cache, "refs", "main"), "w").write(rev)
        stage = os.path.join(args.staging, key)
        os.makedirs(stage, exist_ok=True)

        print(f"\n=== [{key}] {repo} @ {rev[:8]} -> {snap} (conns={args.conns}) ===", flush=True)
        lfs = {k: v for k, v in d["files"].items() if v["sha256"]}
        small = {k: v for k, v in d["files"].items() if not v["sha256"]}

        for idx, (name, want) in enumerate(sorted(lfs.items()), 1):
            dst = os.path.join(snap, name)
            stamp = os.path.join(stage, ".verified", name + ".sha256")
            if os.path.isfile(dst) and os.path.isfile(stamp) and open(stamp).read().strip() == want["sha256"]:
                continue
            # Reuse if already downloaded in snap or stage by modelscope CLI
            for cand in (dst, os.path.join(stage, name)):
                if os.path.isfile(cand) and os.path.getsize(cand) == want["size"]:
                    ok, _ = verify_sha256(cand, want["size"], want["sha256"])
                    if ok:
                        if cand != dst:
                            os.makedirs(os.path.dirname(dst), exist_ok=True)
                            os.replace(cand, dst)
                        os.makedirs(os.path.dirname(stamp), exist_ok=True)
                        open(stamp, "w").write(want["sha256"] + "\n")
                        print(f"  [REUSED {idx}/{len(lfs)}] {name}", flush=True)
                        break
            else:
                print(f"  [{idx}/{len(lfs)}] Fetching {name} ({want['size']/1e9:.2f} GB)...", flush=True)
                download_file_ranged(repo, name, want["size"], want["sha256"], stage, dst, args.conns)
                os.makedirs(os.path.dirname(stamp), exist_ok=True)
                open(stamp, "w").write(want["sha256"] + "\n")

        # Small files
        bad = 0
        for name, want in sorted(small.items()):
            dst = os.path.join(snap, name)
            if os.path.isfile(dst) and git_oid(open(dst, "rb").read()) == want["oid"]:
                continue
            urls = [
                f"https://modelscope.cn/models/{repo}/resolve/master/{urllib.parse.quote(name)}",
                f"https://hf-mirror.com/{repo}/resolve/{rev}/{urllib.parse.quote(name)}",
            ]
            data, err = None, None
            for u in urls:
                for _ in range(3):
                    try:
                        rq = urllib.request.Request(u, headers={"User-Agent": UA})
                        got = urllib.request.urlopen(rq, timeout=120).read()
                        if git_oid(got) == want["oid"]:
                            data = got
                            break
                        err = f"oid mismatch from {u}"
                    except Exception as e:
                        err = e
                if data is not None:
                    break
            if data is None:
                bad += 1
                print(f"  !! small file {name}: {err}", flush=True)
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst + ".part", "wb").write(data)
            os.replace(dst + ".part", dst)
        if bad:
            sys.exit(f"[{key}] {bad} small files failed")
        print(f"[{key}] ALL {len(lfs)} LFS + {len(small)} small files verified!", flush=True)

    print(f"\n=== ALL DONE in {(time.monotonic()-t_all)/60:.1f} min ===", flush=True)


if __name__ == "__main__":
    main()
