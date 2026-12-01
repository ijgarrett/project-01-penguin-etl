#!/usr/bin/env bash
# EC2 user data (runs once as root at first boot on Ubuntu): install Docker
# and git so the pipeline image can be pulled or built on the instance.
# Used by the EC2 extra-credit steps in docs/EXTRA_CREDIT.md.
set -euo pipefail

apt-get update -y
apt-get install -y docker.io git
systemctl enable --now docker
# Let the default user run docker without sudo (takes effect at next login).
usermod -aG docker ubuntu
echo "bootstrap finished" > /var/log/penguin-etl-bootstrap.done
