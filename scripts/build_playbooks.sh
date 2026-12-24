#!/usr/bin/env bash
# Compiles slack-v2/playbooks/playbooks.yaml. Needs fsrpb (pip install fsr-playbooks).
set -euo pipefail
cd "$(dirname "$0")/../slack-v2"
"${FSRPB:-fsrpb}" compile playbooks/playbooks.yaml -o playbooks/playbooks.json "$@"
