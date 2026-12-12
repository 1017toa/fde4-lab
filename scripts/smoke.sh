#!/usr/bin/env bash
# 배포 확인 · bash scripts/smoke.sh http://서버IP
BASE=${1:-http://localhost}
set -e
for port in 9001 9002; do
  echo "== $BASE:$port"
  curl -fsS "$BASE:$port/health"; echo
  curl -fsS "$BASE:$port/.well-known/agent-card.json" | head -c 300; echo
done
