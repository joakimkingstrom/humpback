# syntax=docker/dockerfile:1
# Humpback's images, one per service, each with only what that service uses:
#
#   web     the web app and its API (compose's `frontend`)
#   worker  background jobs, and humpback.network's (compose's `worker`, `echo`, `db-init`)
#   media   reads the music files for the other two (`media`)
#
# They're "distroless": Python and the libraries it needs, and nothing else: no shell, no
# package manager, no coreutils. Everything is built in the stages before and copied over.
# `docker compose exec <service> humpback …` works; a shell doesn't (see the README).
ARG TARGETARCH

# --- the web app -------------------------------------------------------------------
# Static files, the same for every CPU: built natively even for multi-arch images.
FROM --platform=$BUILDPLATFORM node:26-alpine AS web-build
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The version the image is published as (empty for a local build): the page compares it with
# the server's to offer a reload after an update.
ARG HUMPBACK_VERSION=""
RUN VITE_APP_VERSION="$HUMPBACK_VERSION" npm run build

# --- ffmpeg, with only what Humpback asks of it ----------------------------------------
# Previews, loudness, transcoding for shares and the TV screen. A static binary of a few MB
# instead of a complete ffmpeg: what isn't listed here can't be read or made.
FROM alpine:3.23 AS ffmpeg
RUN apk add --no-cache bash build-base nasm pkgconf zlib-dev zlib-static linux-headers
# x264 for the TV screen's video (a still picture), at a fixed commit of its stable branch.
ADD https://code.videolan.org/videolan/x264.git#b35605ace3ddf7c1a5d67a2eb553f034aef41d55 /src/x264
RUN cd /src/x264 \
    && ./configure --prefix=/opt/x264 --enable-static --enable-pic --disable-cli --disable-opencl \
       --bit-depth=8 --chroma-format=420 --disable-interlaced --disable-avs --disable-swscale \
       --disable-lavf --disable-ffms --disable-gpac --disable-lsmash \
    && make -j"$(nproc)" && make install
# The same ffmpeg version as the sonic analyser's (analyser/Dockerfile). The demuxers and
# decoders cover every kind of file a music folder can hold
# (humpback.tags.read.AUDIO_EXTENSIONS), plus the TV screen's picture and its own clip.
ADD --checksum=sha256:8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e \
    https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz /src/
RUN tar -xJf /src/ffmpeg-9.0.2.tar.xz -C /src && cd /src/ffmpeg-9.0.2 \
    && PKG_CONFIG_PATH=/opt/x264/lib/pkgconfig ./configure \
       --prefix=/opt/ffmpeg --pkg-config-flags=--static --extra-ldflags=-static \
       --disable-everything --disable-autodetect --disable-doc --disable-debug \
       --disable-network --disable-ffplay --disable-ffprobe --disable-avdevice \
       --enable-gpl --enable-libx264 --enable-zlib --enable-swresample --enable-swscale \
       --enable-protocol=file,pipe \
       --enable-demuxer=aac,aiff,ape,asf,dsf,flac,image2,matroska,mov,mp3,ogg,wav,wv \
       --enable-decoder=aac,alac,ape,dsd_lsbf,dsd_lsbf_planar,dsd_msbf,dsd_msbf_planar,flac,mp3,mp3float,opus,png,vorbis,wavpack,wmalossless,wmapro,wmav1,wmav2 \
       --enable-decoder=pcm_f32be,pcm_f32le,pcm_f64be,pcm_f64le,pcm_s16be,pcm_s16le,pcm_s24be,pcm_s24le,pcm_s32be,pcm_s32le,pcm_s8,pcm_u8 \
       --enable-parser=aac,flac,h264,mpegaudio,opus,png,vorbis \
       --enable-encoder=aac,alac,flac,libx264,pcm_s16le \
       --enable-muxer=flac,ipod,mp4,null,pcm_s16le \
       --enable-filter=acopy,afade,aformat,anull,areverse,aresample,asetpts,atrim,copy,format,fps,null,scale,setpts,silencedetect,trim \
       --enable-bsf=aac_adtstoasc,extract_extradata \
    && make -j"$(nproc)" && make install && strip /opt/ffmpeg/bin/ffmpeg \
    && /opt/ffmpeg/bin/ffmpeg -hide_banner -version | head -1

# --- pg_dump and pg_restore, for backups ---------------------------------------------------
# Static binaries of these two alone, of the database's version (compose's `db`): a pg_dump
# reads databases of its own version and older ones, so a newer `db` needs a newer one here.
# (The _shlib libraries have the functions the shared libpq would have brought along.)
FROM alpine:3.23 AS pg-tools
RUN apk add --no-cache build-base bison flex perl linux-headers \
    openssl-dev openssl-libs-static zlib-dev zlib-static
ADD --checksum=sha256:441dfae4280cae3e0425e5f876f80559fb0731c140f1aae22b3e5a54d0411bfd \
    https://ftp.postgresql.org/pub/source/v18.7/postgresql-18.7.tar.bz2 /src/
RUN tar -xjf /src/postgresql-18.7.tar.bz2 -C /src && cd /src/postgresql-18.7 \
    && ./configure --without-readline --without-icu --with-openssl \
    && make -s -j"$(nproc)" -C src/backend generated-headers \
    && make -s -j"$(nproc)" -C src/bin/pg_dump pg_dump pg_restore \
        LDFLAGS_EX="-static -lpgcommon_shlib -lpgport_shlib" \
    && mkdir /out && cp src/bin/pg_dump/pg_dump src/bin/pg_dump/pg_restore /out/ \
    && strip /out/pg_dump /out/pg_restore \
    && /out/pg_dump --version && /out/pg_restore --version

# --- fpcalc (Chromaprint) for identifying files by sound ----------------------------
# The official static builds (a couple of MB), checked against their published digests.
FROM scratch AS fpcalc-amd64
ADD --checksum=sha256:c968ad4a0821592a79b158fb2e1f46cbe0a22a0a1dbc0743c67d68e75d15d2bb \
    https://github.com/acoustid/chromaprint/releases/download/v1.6.2/chromaprint-fpcalc-1.6.2-linux-x86_64.tar.gz /fpcalc.tar.gz
FROM scratch AS fpcalc-arm64
ADD --checksum=sha256:3aa1498126ed272d805bc9d081c77965c9e1e1a0891bb112c13b56ef2ad47bad \
    https://github.com/acoustid/chromaprint/releases/download/v1.6.2/chromaprint-fpcalc-1.6.2-linux-arm64.tar.gz /fpcalc.tar.gz
FROM fpcalc-${TARGETARCH} AS fpcalc-download
FROM alpine:3.23 AS fpcalc
RUN --mount=from=fpcalc-download,source=/fpcalc.tar.gz,target=/tmp/fpcalc.tar.gz \
    mkdir /out && tar -xzf /tmp/fpcalc.tar.gz -C /out --strip-components=1 \
    && test -x /out/fpcalc

# --- Python and the packages ------------------------------------------------------------
# The base the images get Python from: the same Debian (13) as the distroless runtime, so the
# libraries copied across match its glibc.
FROM gcr.io/distroless/cc-debian13:nonroot AS distroless
FROM python:3.15-slim-trixie AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
    && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
# What the runtime images get: Python without what a server never uses, and the libraries
# Python and the packages link to that the distroless base hasn't got.
COPY --from=distroless / /base/
COPY docker/rootfs.sh /usr/local/sbin/rootfs.sh
# The app's user (uid 1000, as before), beside the base's own.
RUN { cat /base/etc/passwd; echo 'humpback:x:1000:1000:humpback:/app:/sbin/nologin'; } \
      > /etc/passwd-humpback \
    && { cat /base/etc/group; echo 'humpback:x:1000:'; } > /etc/group-humpback

# The media service: the four packages it imports, nothing of the server.
FROM python-build AS media-build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-install-project
COPY backend/README.md ./
COPY backend/src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-default-groups \
    && rootfs.sh /rootfs

# The rest of the server (web, worker, echo, migrations).
FROM python-build AS server-build
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group server --no-install-project
COPY backend/README.md backend/alembic.ini ./
COPY backend/src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group server \
    && rootfs.sh /rootfs

# The version, for Settings → About: in a file, not the environment (a deployment's own
# HUMPBACK_VERSION, the image tag it pulls, mustn't change which version the image says it
# is). Set by the publish workflow; left empty, the app reports its package version -dev.
FROM alpine:3.23 AS build-info
ARG HUMPBACK_VERSION=""
ARG HUMPBACK_COMMIT=""
RUN mkdir /out && printf '{"version": "%s", "commit": "%s"}\n' \
    "$HUMPBACK_VERSION" "$HUMPBACK_COMMIT" > /out/build.json

# Folders the app writes to, owned by its user (uid 1000, as before): the volumes mounted on
# them start out writable for it. (The ones shared with Tailscale's container, for web.)
FROM alpine:3.23 AS folders
RUN mkdir -p /out/data /out/tailscale-config /out/var/run/tailscale \
    && chown -R 1000:1000 /out

# --- the runtime images --------------------------------------------------------------------
FROM distroless AS runtime
ENV PATH=/app/.venv/bin:/usr/local/bin:/usr/bin:/bin \
    LD_LIBRARY_PATH=/usr/local/lib \
    LANG=C.UTF-8 \
    HOME=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data
COPY --from=python-build /etc/passwd-humpback /etc/passwd
COPY --from=python-build /etc/group-humpback /etc/group
WORKDIR /app

FROM runtime AS media
COPY --from=media-build /rootfs/ /
COPY --from=build-info /out/build.json /app/build.json
USER 1000:1000
CMD ["humpback", "media"]

# web and worker start alike (the same layers, kept once in the registry), then each adds
# its own: the web app's files, or fpcalc and the backups' tools.
FROM runtime AS server
COPY --from=server-build /rootfs/ /
COPY --from=ffmpeg /opt/ffmpeg/bin/ffmpeg /usr/local/bin/ffmpeg
COPY --from=folders --chown=1000:1000 /out/data /data
ENV FFMPEG_PATH=/usr/local/bin/ffmpeg

FROM server AS worker
COPY --from=fpcalc /out/fpcalc /usr/local/bin/fpcalc
COPY --from=pg-tools /out/ /usr/local/bin/
COPY --from=build-info /out/build.json /app/build.json
USER 1000:1000
CMD ["humpback", "worker"]

FROM server AS web
COPY --from=folders --chown=1000:1000 /out/tailscale-config /tailscale-config
COPY --from=folders --chown=1000:1000 /out/var/run/tailscale /var/run/tailscale
COPY --from=web-build /web/dist /app/static
COPY --from=build-info /out/build.json /app/build.json
ENV STATIC_DIR=/app/static \
    PORT=8080
EXPOSE 8080
USER 1000:1000
CMD ["humpback", "web"]
