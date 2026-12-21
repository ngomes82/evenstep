FROM rust:1.100.1-slim-bookworm

RUN test "$(uname -m)" = x86_64 && grep -qw avx2 /proc/cpuinfo || \
    { echo "Rattle needs an x86-64 Linux CPU with AVX2" >&2; exit 1; }

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates clang curl diffutils file gawk git \
        libssl-dev linux-perf lld musl-tools pkg-config python3 rsync time unzip xz-utils zip zstd \
    && rm -rf /var/lib/apt/lists/*

# Bazelisk selects Bazel for the upstream workspace.
RUN curl --fail --location --retry 3 --silent --show-error \
        https://github.com/bazelbuild/bazelisk/releases/download/v1.27.0/bazelisk-linux-amd64 \
        -o /usr/local/bin/bazel \
    && echo "e1508323f347ad1465a887bc5d2bfb91cffc232d11e8e997b623227c6b32fb76  /usr/local/bin/bazel" | sha256sum -c - \
    && chmod 0755 /usr/local/bin/bazel

RUN useradd --create-home --uid 1000 dev \
    && install -d -o dev -g dev /opt/rattle /home/dev/.cache
USER dev
ENV HOME=/home/dev
WORKDIR /opt/rattle
ARG RATTLE_REV=3237c1496bb7566637d2bacf51c67d8c984d4e56
RUN git init -q \
    && git remote add origin https://github.com/anthropics/rattle.git \
    && git fetch --depth=1 --no-tags origin "$RATTLE_REV" \
    && git checkout --detach FETCH_HEAD \
    && git rev-parse HEAD > /home/dev/rattle-revision \
    && test "$(cat /home/dev/rattle-revision)" = "$RATTLE_REV"

# Add the target inside antt/ so rustup respects its toolchain selection.
WORKDIR /opt/rattle/antt
RUN rustup target add x86_64-unknown-linux-musl
WORKDIR /opt/rattle/rattle
RUN ./bootstrap.sh && test -x build/rattle
CMD ["bash", "/tests/check-rattle.sh"]
