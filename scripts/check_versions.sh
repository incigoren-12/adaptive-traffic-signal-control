#!/usr/bin/env bash
# Prints tool versions and image digests so both machines can be compared line by line.
# Windows: run inside Git Bash.
echo "docker:  $(docker version --format '{{.Server.Version}}')"
echo "compose: $(docker compose version --short)"
echo "git:     $(git --version)"
echo "sumo:    $(sumo --version | head -n 1)"
echo "python:  $(python --version)"
docker images --digests --format '{{.Repository}}:{{.Tag}} {{.Digest}}' | sort
