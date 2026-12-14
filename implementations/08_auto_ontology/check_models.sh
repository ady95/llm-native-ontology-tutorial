#!/usr/bin/env bash
# Auto Ontology 이미지로 모델 연결을 점검한다. 튜토리얼 수정(P1~P3)을 켜고 끈 경우를 비교한다 — 18장.
#   bash implementations/08_auto_ontology/check_models.sh > implementations/08_auto_ontology/results/models_<시각>.txt
set -u
cd "$(dirname "$0")"
run() {  # run <설명> <케이스> [환경 변수 덮어쓰기...]
  local label=$1 case=$2; shift 2
  local envs=(); for e in "$@"; do envs+=(-e "$e"); done
  echo "== $label"
  docker compose -p ao-tutorial -f upstream/docker-compose.yml -f compose.tutorial.yml run --rm --no-deps -T \
    --entrypoint python -e PYTHONPATH=/app -v "$PWD/ao_model_check.py:/check/ao_model_check.py:ro" "${envs[@]}" \
    ingestion-service /check/ao_model_check.py "$case" 2>&1 | grep -E "^RESULT|Error|error" | tail -3
}
run "P1 켬: 채팅"                     chat
run "P1 끔: 채팅 (openai/ 접두어 그대로)" chat OPENAI_STRIP_PROVIDER_PREFIX=
run "P2 켬: 구조화 출력 (tool calling)"  structured
run "P2 끔: 구조화 출력 (json_schema)"    structured STRUCTURED_OUTPUT_METHOD=
run "임베딩 차원"                        embed
run "리랭커"                             rerank
run "P3 켬: 새 벡터 테이블에 쓰기 (1024)"   vdb_write
run "P3 끔: 새 벡터 테이블에 쓰기 (upstream 기본값 2048)" vdb_write EMBED_VECTOR_SIZE=2048
