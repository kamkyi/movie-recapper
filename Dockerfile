# RecapForge runtime image: the one toolchain (Python, FFmpeg + libass, ICU, fonts)
# used for pipeline work and final renders, so output matches across machines.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RECAPFORGE_IN_CONTAINER=1 \
    RECAPFORGE_FONT_DIR=/usr/local/share/fonts/recapforge \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git build-essential pkg-config \
      python3.12 python3.12-venv python3.12-dev \
      ffmpeg \
      fontconfig fonts-sil-padauk fonts-noto-core \
      libpq-dev postgresql-client \
      libicu-dev libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Subtitle fonts: Pyidaungsu pinned by commit + sha256, Padauk fallback.
COPY scripts/bootstrap.sh /opt/recapforge/bootstrap.sh
RUN bash /opt/recapforge/bootstrap.sh --fonts-only

RUN python3.12 -m venv "$VIRTUAL_ENV" && pip install --no-cache-dir --upgrade pip

WORKDIR /app
CMD ["scripts/bootstrap.sh", "--check-only"]
