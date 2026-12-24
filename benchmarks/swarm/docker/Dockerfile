# UNTESTED: written without running Docker. Docker Desktop on Mac has no KVM; use a Linux host, for example a public GitHub Actions ubuntu runner
#
# Approach: budtmo/docker-android (https://github.com/budtmo/docker-android). This image adds Python and a Linux
# build of droidpath-mcp on top of its emulator image, so benchmarks/swarm/run.py can run inside it.
# Run with `--device /dev/kvm`. Linux x86_64 only.
#
# Every tag and version below is a variable with a TODO: none of them was looked up or checked.

# TODO: pick a tag of budtmo/docker-android that exists and matches Android 13 (API 33) with Google APIs.
ARG BASE_IMAGE=budtmo/docker-android
ARG BASE_TAG=TODO_TAG
FROM ${BASE_IMAGE}:${BASE_TAG}

USER root

# Python for run.py (it needs only the standard library).
RUN apt-get update && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*

# A Linux x86_64 build of the server, made on the host with `cargo build --release -p droidpath-mcp`
# and copied into the build context next to this file.
COPY droidpath-mcp /usr/local/bin/droidpath-mcp

# The daemon jar: (cd android-daemon && ./scripts/build-dex.sh), copied into the build context.
COPY android-daemon.jar /opt/droidpath/android-daemon.jar

# The repository is mounted at /repo at run time, see docker-compose.yml.
WORKDIR /repo

# TODO: check what the base image's entrypoint starts. The compose file sets the command itself.
