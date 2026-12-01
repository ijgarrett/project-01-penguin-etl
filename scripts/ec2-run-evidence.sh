#!/usr/bin/env bash
# Run the pipeline in Docker and print evidence of where and how it ran.
# Meant for the EC2 extra credit (docs/EXTRA_CREDIT.md), but works anywhere.
#
# Usage, from the top directory of the repository:
#   bash scripts/ec2-run-evidence.sh [IMAGE] | tee ec2-run.txt
#
# IMAGE defaults to penguin-etl:1.0.0, which is built from this checkout.
# Pass ghcr.io/ijgarrett/penguin-etl:1.0.0 to pull the published image instead.
set -euo pipefail

IMAGE="${1:-penguin-etl:1.0.0}"

if [[ ! -f Dockerfile || ! -f data/penguins.csv ]]; then
    echo "Run this script from the top directory of the repository." >&2
    exit 1
fi

# Read one value from the EC2 instance metadata service (IMDSv2).
metadata() {
    local token
    token=$(curl -sf -m 2 -X PUT "http://169.254.169.254/latest/api/token" \
        -H "X-aws-ec2-metadata-token-ttl-seconds: 60") || { echo "unavailable (not on EC2)"; return; }
    curl -sf -m 2 -H "X-aws-ec2-metadata-token: $token" \
        "http://169.254.169.254/latest/meta-data/$1" || echo "unavailable"
}

echo "== Where this ran"
echo "date (UTC):     $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "hostname:       $(hostname)"
echo "instance id:    $(metadata instance-id)"
echo "instance type:  $(metadata instance-type)"
echo "region/zone:    $(metadata placement/availability-zone)"
echo "public IP:      $(metadata public-ipv4)"
echo "OS:             $(. /etc/os-release && echo "$PRETTY_NAME")"
echo "docker:         $(docker --version)"
echo

if [[ "$IMAGE" == ghcr.io/* ]]; then
    echo "== Pull the published image (no build)"
    echo "\$ docker pull $IMAGE"
    docker pull "$IMAGE"
else
    echo "== Build the image"
    echo "\$ docker build -t $IMAGE ."
    docker build -q -t "$IMAGE" .
fi
echo

mkdir -p output
rm -f output/summary.csv output/rejected_records.csv output/metrics.json

echo "== Run the pipeline"
echo "\$ docker run --rm -v \"\$(pwd)/data:/app/data:ro\" -v \"\$(pwd)/output:/app/output\" $IMAGE"
docker run --rm -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" "$IMAGE"
echo "exit status: $?"
echo

echo "== Saved output on the host, after the container exited"
docker ps -a --filter "ancestor=$IMAGE" --format '{{.ID}}' | grep -q . \
    && echo "(a container from $IMAGE still exists)" \
    || echo "(no container from $IMAGE remains: the files below persist on the host)"
ls -l output/
echo
echo "\$ cat output/summary.csv"
cat output/summary.csv
echo
echo "\$ cat output/metrics.json"
cat output/metrics.json
echo
if diff -u expected_output/summary.csv output/summary.csv; then
    echo "output/summary.csv matches expected_output/summary.csv"
else
    echo "output/summary.csv differs from expected_output/summary.csv" >&2
    exit 1
fi
