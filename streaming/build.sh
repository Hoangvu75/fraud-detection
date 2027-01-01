#!/usr/bin/env bash
set -euo pipefail

# The script can be started from any folder, so the project path comes from this file.
root="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$HOME/.m2"
# Maven writes under HOME, and that directory is not writable for an arbitrary user id.
# The tests open a local table through Hadoop, which fails when the user id has no name.
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --env HOME=/tmp \
  --volume /etc/passwd:/etc/passwd:ro \
  --volume "$root:/project" \
  --volume "$HOME/.m2:/maven" \
  --workdir /project \
  maven:3-eclipse-temurin-17 \
  mvn --batch-mode -Dmaven.repo.local=/maven/repository package
