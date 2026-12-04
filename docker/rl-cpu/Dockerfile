FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS python-base

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates python3.12 python3.12-venv \
    && rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/opt/rl-venv \
    PIP_DISABLE_PIP_VERSION_CHECK=1
ENV PATH="/opt/rl-venv/bin:${PATH}"

RUN python3.12 -m venv "$VIRTUAL_ENV"

FROM python-base AS wheelhouse

COPY requirements-cpu.lock torch-cpu.lock /opt/rl-lock/
RUN python -m pip download --no-cache-dir --only-binary=:all: --require-hashes \
        --no-deps --index-url https://download.pytorch.org/whl/cpu \
        --dest /wheelhouse -r /opt/rl-lock/torch-cpu.lock \
    && python -m pip download --no-cache-dir --only-binary=:all: --require-hashes \
        --index-url https://pypi.org/simple --find-links /wheelhouse \
        --dest /wheelhouse -r /opt/rl-lock/requirements-cpu.lock \
    && python -c 'from pathlib import Path; files = list(Path("/wheelhouse").glob("*.whl")); print(f"Wheelhouse: {len(files)} wheels, {sum(p.stat().st_size for p in files)} bytes")'

FROM python-base AS runtime

COPY requirements-cpu.lock torch-cpu.lock /opt/rl-lock/
RUN --network=none --mount=type=bind,from=wheelhouse,source=/wheelhouse,target=/wheelhouse \
    python -m pip install --no-cache-dir --no-index --find-links /wheelhouse \
        --only-binary=:all: --require-hashes -r /opt/rl-lock/requirements-cpu.lock \
    && python -m pip check

ENV PYTHONPATH=/workspace/src
WORKDIR /workspace
USER 1000:1000
