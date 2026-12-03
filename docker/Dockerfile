FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391

ARG USER_UID=1000
ARG USER_GID=1000
ARG GZ_HARMONIC_VERSION=1.0.0-1~noble
ARG GZ_SIM_VERSION=8.15.0-1~noble

RUN set -eux; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates curl; \
    curl --fail --silent --show-error --location --retry 3 \
        https://packages.osrfoundation.org/gazebo.gpg \
        --output /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg; \
    echo '15d0300460e0c9c0efb21fa9770c0bf228988a07d71c4fac985c2161954a25a4  /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg' \
        | sha256sum --check; \
    printf 'deb [arch=%s signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable noble main\n' \
        "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/gazebo-stable.list; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        git python3.12 python3.12-venv \
        "gz-harmonic=${GZ_HARMONIC_VERSION}" \
        "gz-sim8-cli=${GZ_SIM_VERSION}" \
        "libgz-sim8=${GZ_SIM_VERSION}"; \
    rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test "$USER_UID" -gt 0; \
    test "$USER_GID" -gt 0; \
    userdel --remove ubuntu; \
    if ! getent group "$USER_GID" > /dev/null; then groupadd --gid "$USER_GID" developer; fi; \
    useradd --uid "$USER_UID" --gid "$USER_GID" --create-home --shell /bin/bash developer; \
    install -d -o "$USER_UID" -g "$USER_GID" /opt/venv /workspace

ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

USER developer
COPY requirements.txt /tmp/requirements.txt
RUN python3.12 -m venv "$VIRTUAL_ENV" \
    && python -m pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt

WORKDIR /workspace
