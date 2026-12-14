#!/usr/bin/env bash
# 의미 계층을 지우고 다시 컴파일하기를 N번 반복해, 실행마다 결과가 얼마나 달라지는지 본다 (19장).
#   bash compile_runs.sh 2 3     # run2, run3을 만든다
# 전제: make_env.py --function-calling --compile 로 만든 .env로 ao-tutorial 스택이 떠 있다.
set -euo pipefail
cd "$(dirname "$0")"
FIRST=${1:-2}
LAST=${2:-$FIRST}
PY=${PY:-../../.venv/bin/python}

# 수집 서비스(3002)는 호스트에 열지 않았으므로 컨테이너 안에서 호출한다.
call() {
  docker exec ao-tutorial-ingestion-service-1 python -c "
import json, sys, urllib.request
req = urllib.request.Request('http://localhost:3002$2', method='$1')
print(urllib.request.urlopen(req, timeout=30).read().decode())"
}

for n in $(seq "$FIRST" "$LAST"); do
  before=$(call GET /semantic/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["last_success_at"])')
  echo "run$n: reset 요청 (직전 성공 $before)"
  call POST "/semantic/reset?database_name=manufacturing" >/dev/null
  for _ in $(seq 1 120); do
    sleep 10
    st=$(call GET /semantic/status)
    last=$(echo "$st" | python3 -c 'import json,sys; print(json.load(sys.stdin)["last_success_at"])')
    running=$(echo "$st" | python3 -c 'import json,sys; print(json.load(sys.stdin)["running"])')
    if [ "$running" = "False" ] && [ "$last" != "$before" ]; then break; fi
  done
  echo "run$n: 완료 $last"
  $PY extract_ontology.py --out "results/ontology_run$n.json" >/dev/null
done
$PY extract_ontology.py --score results/ontology_run*.json
