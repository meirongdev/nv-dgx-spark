#!/usr/bin/env bash
# 在 **S1** 上构建 dsv411214 的引擎镜像 —— 与上游 scripts/prepare.sh 第 2 步同源，
# 仅在临时构建上下文中把外网源码改为本机 172.17.0.1 HTTP 离线包（均已校验 SHA-256）+
# 清华 APT/PyPI，并保持全部补丁（0001-0110）、编译参数与上游 image_hash() 严格一致。
set -euo pipefail
cd /home/admin/dsv41-1214-recipe
source ./scripts/config.sh

STAGE_DIR="${STAGE_DIR:-/home/admin/dsv411214-gitsrv/tarballs}"
HTTP_PORT=19418
hash=$(image_hash)
echo "IMAGE=$IMAGE  hash=$hash  TF_REF=$TF_REF"

for f in \
  tensorfold-83b5b7f1.tar.xz \
  tf-overlay-83b5b7f1.tar.xz \
  xgrammar-v0.2.8.tar.gz \
  libjpeg-turbo-3.1.4.1.tar.gz \
  libwebp-1.6.0.tar.gz; do
  [ -s "$STAGE_DIR/$f" ] || { echo "FAIL: 缺少 $STAGE_DIR/$f"; exit 1; }
done

cleanup() {
  [ -n "${HTTP_PID:-}" ] && kill "$HTTP_PID" 2>/dev/null || true
  [ -n "${ctx:-}" ] && rm -rf -- "$ctx"
}
trap cleanup EXIT

python3 -m http.server "$HTTP_PORT" --bind 172.17.0.1 --directory "$STAGE_DIR" >/dev/null 2>&1 &
HTTP_PID=$!
sleep 1

mkdir -p "$STATE_DIR"
ctx=$(mktemp -d "$STATE_DIR/build.XXXXXX")
cp zig/Dockerfile "$ctx/Dockerfile"
mkdir -p "$ctx/patches-upstream"
cp -r zig/patches-upstream/. "$ctx/patches-upstream/"

python3 - "$ctx/Dockerfile" "$HTTP_PORT" <<'PY'
import sys
path, port = sys.argv[1], sys.argv[2]
txt = open(path).read()

# 1. APT 清华 Ubuntu Ports + PyPI 清华源（加 xz-utils 供解包 tensorfold-83b5b7f1.tar.xz）
old_apt = "RUN apt-get update && apt-get install -y --no-install-recommends \\"
new_apt = (
    "RUN sed -i 's|http://ports.ubuntu.com|http://mirrors.tuna.tsinghua.edu.cn|g' "
    "/etc/apt/sources.list /etc/apt/sources.list.d/*.sources 2>/dev/null || true && \\\n"
    "    apt-get update && apt-get install -y --no-install-recommends xz-utils \\"
)
assert old_apt in txt, "apt block not found"
txt = txt.replace(old_apt, new_apt, 1)

old_pip = "pip install --no-cache-dir av"
new_pip = "pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple av"
assert old_pip in txt, "pip block not found"
txt = txt.replace(old_pip, new_pip, 1)

# 1.5 Zig 0.17.0 若本机已有旧 1017 镜像（同 ZIG_SHA256 验证构建），直接 COPY --from 复用免外网超时
zig_start = txt.index("RUN ok=0; \\")
zig_end = txt.index("/opt/zig/zig version", zig_start) + len("/opt/zig/zig version")
txt = (
    txt[:zig_start]
    + 'COPY --from=tensorfold-dsv41:exl3-tp2-8a98ae503d85 /opt/zig /opt/zig\n'
    + 'RUN test "$(/opt/zig/zig version)" = "${ZIG_VERSION}"'
    + txt[zig_end:]
)

# 2. TensorFold @ 83b5b7f1 改由本地已校验 SHA-256 的 tar.xz 解包
old_tf = (
    'RUN git init -q /tensorfold && cd /tensorfold && git remote add origin "${TF_REPO}" && \\\n'
    '    git fetch -q --depth 1 origin "${TF_REF}" && git checkout -q --detach FETCH_HEAD && \\\n'
    '    test "$(git rev-parse HEAD)" = "${TF_REF}"'
)
new_tf = (
    f'RUN curl -fsSL -o /tmp/tf.tar.xz http://172.17.0.1:{port}/tensorfold-83b5b7f1.tar.xz && \\\n'
    '    echo "67c2832b2f0e384e7c2bbd3b99ba9c1de67448e14bd3bb7276cbe0be9277f2af  /tmp/tf.tar.xz" | sha256sum -c - && \\\n'
    f'    curl -fsSL -o /tmp/tf-ov.tar.xz http://172.17.0.1:{port}/tf-overlay-83b5b7f1.tar.xz && \\\n'
    '    echo "0e5eaa54fd69a496e23c076946031092f73470ff63d98624cf9e8bd5adc1198b  /tmp/tf-ov.tar.xz" | sha256sum -c - && \\\n'
    '    mkdir -p /tensorfold && tar -xJf /tmp/tf.tar.xz --strip-components=1 -C /tensorfold && \\\n'
    '    tar -xJf /tmp/tf-ov.tar.xz -C /tensorfold && rm /tmp/tf.tar.xz /tmp/tf-ov.tar.xz'
)
assert old_tf in txt, "TF block not found"
txt = txt.replace(old_tf, new_tf, 1)

# 3. xgrammar v0.2.8 + submodules 改由本地 tarball 解包（仍保留 XGRAMMAR_COMMIT 断言）
old_xg = (
    'RUN git clone -q --depth 1 --branch "${XGRAMMAR_TAG}" --recurse-submodules --shallow-submodules \\\n'
    '      https://github.com/mlc-ai/xgrammar /deps/xgrammar && \\'
)
new_xg = (
    f'RUN mkdir -p /deps && curl -fsSL http://172.17.0.1:{port}/xgrammar-v0.2.8.tar.gz | tar --no-same-owner -xz -C /deps && \\\n'
    '    mv /deps/xgrammar-src /deps/xgrammar && \\'
)
assert old_xg in txt, "xgrammar block not found"
txt = txt.replace(old_xg, new_xg, 1)

# 4. libjpeg-turbo 与 libwebp 改由本地 HTTP 下载（仍走上游原版 SHA-256 强校验）
txt = txt.replace(
    'https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/${JPEG_TURBO_VERSION}/libjpeg-turbo-${JPEG_TURBO_VERSION}.tar.gz',
    f'http://172.17.0.1:{port}/libjpeg-turbo-${{JPEG_TURBO_VERSION}}.tar.gz',
)
txt = txt.replace(
    'https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-${WEBP_VERSION}.tar.gz',
    f'http://172.17.0.1:{port}/libwebp-${{WEBP_VERSION}}.tar.gz',
)

open(path, "w").write(txt)
PY

docker build -t "$IMAGE" -f "$ctx/Dockerfile" \
  --build-arg BASE_IMAGE="$BASE_IMAGE" \
  --build-arg TF_REPO="$TF_REPO" \
  --build-arg TF_REF="$TF_REF" \
  --build-arg ZIG_VERSION="$ZIG_VERSION" \
  --build-arg ZIG_SHA256="$ZIG_SHA256" \
  --build-arg ZIG_MIRRORS="$ZIG_MIRRORS" \
  --build-arg IMAGE_HASH="$hash" \
  "$ctx"

got=$(docker image inspect -f '{{index .Config.Labels "tf.hash"}} {{index .Config.Labels "tf.ref"}}' "$IMAGE")
[ "$got" = "$hash $TF_REF" ] || { echo "FAIL: 镜像 label 是 [$got]"; exit 1; }
echo "DONE: $IMAGE  labels: tf.hash=$hash tf.ref=$TF_REF"
