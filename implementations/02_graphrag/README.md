# 02_graphrag

B2. GraphRAG (Microsoft GraphRAG 3.3.0) — 책 07장

| 파일 | 내용 |
|---|---|
| settings.yaml | GraphRAG 설정. 입력은 공통 데이터셋 문서 26개, 엔티티 유형은 제조 도메인으로 교체 |
| run.py | 저장소 .env 값을 GraphRAG 설정으로 넘겨 graphrag CLI 실행 (prompts, index, query) |
| query_json.py | 질의 1회 실행 결과를 JSON으로 출력 (GraphRAG 가상환경에서 실행, 토큰 집계 포함) |
| graphrag_system.py | 평가 러너용 래퍼 (`--system b2-local`, `--system b2-global`) |

GraphRAG는 의존성이 많아 별도 가상환경에 설치한다.

```bash
python3 -m venv .venv-graphrag
.venv-graphrag/bin/pip install graphrag==3.3.0

python implementations/02_graphrag/run.py prompts     # graphrag init 의 기본 프롬프트 생성
python implementations/02_graphrag/run.py index       # 인덱싱 (LLM 약 200회 호출)
python implementations/02_graphrag/run.py query local "설비 E-305의 교체 이력은?"

python -m benchmark.runners.run_seed --system b2-local --runs 3
python -m benchmark.runners.run_seed --system b2-global --runs 3
```

프롬프트(prompts/)는 Microsoft GraphRAG(MIT 라이선스)가 `graphrag init`으로 만드는 기본 프롬프트이며 저장소에 넣지 않는다.
인덱스 산출물(output/, cache/, logs/)도 저장소에 넣지 않는다.

settings.yaml 은 환경 변수 치환을 거치므로 정규식의 달러 기호는 `$$` 로 쓴다.
