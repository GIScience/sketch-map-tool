FROM mcr.microsoft.com/devcontainers/base:ubuntu26.04
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

RUN rm -f /etc/apt/apt.conf.d/docker-clean; \
    echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt update \
    && apt install -y --no-upgrade --no-install-recommends \
        build-essential \
        python3-dev \
        git \
        ca-certificates \
        libfreetype6-dev \
        libpq-dev \
        libzbar0 \
        libgl1 \
        libglib2.0-dev \
        libcairo2

