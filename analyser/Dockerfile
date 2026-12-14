# syntax=docker/dockerfile:1
# humpback-sonic by itself: the analyser, and nothing of Humpback's server. Built from the
# repository's root (`docker build -f analyser/Dockerfile .`), for the script it shares with
# Humpback's images (docker/rootfs.sh). The models aren't in the image: they're downloaded on
# the first run into /models, which wants a volume.
#
# "Distroless", as Humpback's images: Python, the libraries it needs and the analyser, and
# nothing else: no shell, no package manager, no coreutils.

# --- FFmpeg's libraries, with only what reading music asks of them -------------------------
# PyAV is built against these instead of the 100 MB of FFmpeg its wheels bring. The same
# FFmpeg version as those wheels (PyAV 19.0.2 brings 9.0.2), so files are read the same:
# the same packets (a file's identity in sonic.db) and the same sound. The demuxers and
# decoders cover every kind of file a music folder can hold; the filters are what PyAV's
# resampler builds its graph from.
FROM python:3.14-slim-trixie AS ffmpeg
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential nasm pkg-config xz-utils \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e \
    https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz /src/
RUN tar -xJf /src/ffmpeg-9.0.2.tar.xz -C /src && cd /src/ffmpeg-9.0.2 \
    && ./configure \
       --prefix=/opt/ffmpeg --enable-shared --disable-static \
       --disable-everything --disable-autodetect --disable-programs --disable-doc \
       --disable-debug --disable-network \
       --enable-protocol=file \
       --enable-demuxer=aac,aiff,ape,asf,dsf,flac,matroska,mov,mp3,ogg,wav,wv \
       --enable-decoder=aac,alac,ape,dsd_lsbf,dsd_lsbf_planar,dsd_msbf,dsd_msbf_planar,flac,mp3,mp3float,opus,vorbis,wavpack,wmalossless,wmapro,wmav1,wmav2 \
       --enable-decoder=pcm_f32be,pcm_f32le,pcm_f64be,pcm_f64le,pcm_s16be,pcm_s16le,pcm_s24be,pcm_s24le,pcm_s32be,pcm_s32le,pcm_s8,pcm_u8 \
       --enable-parser=aac,flac,mpegaudio,opus,vorbis \
       --enable-filter=abuffer,abuffersink,aformat,anull,aresample \
    && make -j"$(nproc)" && make install \
    && strip --strip-unneeded /opt/ffmpeg/lib/*.so.*

# --- Python and the packages ------------------------------------------------------------
FROM gcr.io/distroless/cc-debian13:nonroot AS distroless
FROM python:3.14-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends binutils build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ffmpeg /opt/ffmpeg /opt/ffmpeg
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PKG_CONFIG_PATH=/opt/ffmpeg/lib/pkgconfig \
    LD_LIBRARY_PATH=/opt/ffmpeg/lib
WORKDIR /app
COPY --from=distroless / /base/
COPY docker/rootfs.sh /usr/local/sbin/rootfs.sh
# PyAV from its source, against the FFmpeg above; and without huggingface-hub (tokenizers
# asks for it, but the tokenizer is read from a file here) or what only it uses.
ARG UV_SYNC="uv sync --locked --no-dev --no-binary-package av \
    --no-install-package huggingface-hub --no-install-package hf-xet \
    --no-install-package httpx2 --no-install-package httpcore2 --no-install-package h11 \
    --no-install-package anyio --no-install-package idna --no-install-package truststore \
    --no-install-package click --no-install-package filelock --no-install-package fsspec \
    --no-install-package pyyaml --no-install-package tqdm"
COPY analyser/pyproject.toml analyser/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv $UV_SYNC --no-install-project
COPY analyser/README.md ./
COPY analyser/src ./src
RUN --mount=type=cache,target=/root/.cache/uv $UV_SYNC \
    && rootfs.sh /rootfs \
    # onnx's own test models (thousands of them) and what onnxruntime brings for making and
    # converting models, which the analyser only runs.
    && rm -rf /rootfs/app/.venv/lib/python3*/site-packages/onnx/backend/test \
    && rm -rf /rootfs/app/.venv/lib/python3*/site-packages/onnxruntime/transformers \
              /rootfs/app/.venv/lib/python3*/site-packages/onnxruntime/quantization \
              /rootfs/app/.venv/lib/python3*/site-packages/onnxruntime/tools \
    && mkdir -p /out/sonic /out/models /out/music \
    # The same user as Humpback's images (uid 1000), so they can share the results' volume.
    && { cat /base/etc/passwd; echo 'humpback:x:1000:1000:humpback:/app:/sbin/nologin'; } \
      > /out/passwd \
    && { cat /base/etc/group; echo 'humpback:x:1000:'; } > /out/group

# --- the image ------------------------------------------------------------------------------
FROM distroless
COPY --from=build /rootfs/ /
COPY --from=build /out/passwd /out/group /etc/
COPY --from=build --chown=1000:1000 /out/sonic /sonic
COPY --from=build --chown=1000:1000 /out/models /models
COPY --from=build /out/music /music
ENV PATH=/app/.venv/bin:/usr/local/bin:/usr/bin:/bin \
    LD_LIBRARY_PATH=/usr/local/lib:/opt/ffmpeg/lib \
    LANG=C.UTF-8 \
    HOME=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HUMPBACK_SONIC_DB=/sonic/sonic.db \
    HUMPBACK_SONIC_MODELS=/models
WORKDIR /app
USER 1000:1000

# Fail the build if the analyser can't start (a missing library, say).
RUN ["humpback-sonic", "--version"]
RUN ["python3", "-c", "import av, onnx, onnxruntime, tokenizers"]

# Analyse /music, then look again every hour for what's new.
CMD ["humpback-sonic", "watch", "/music"]
