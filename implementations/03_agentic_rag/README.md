# 03_agentic_rag

B3. Agentic RAG + SQL (LangGraph) — 책 08장

| 도구 | 하는 일 |
|---|---|
| search_documents | 06장 개선판과 같은 하이브리드 검색 + 리랭킹 |
| list_tables | erp, mes, qms, cmms 스키마의 테이블·컬럼 목록 |
| run_sql | 읽기 전용 SELECT 실행 (15초 제한, 최대 50행) |
| create_maintenance_request | 정비 요청 등록 (기준선이므로 정책 검사 없음) |

```bash
pip install -e ".[agent]"
python implementations/01_basic_rag/index.py   # 문서 색인 (06장에서 했다면 생략)
python -m benchmark.runners.run_seed --system b3 --runs 3
```

`ChatOpenAI(use_responses_api=False)`로 Chat Completions API를 쓴다. OpenAI 호환 서버 대부분이 지원하는 방식이다.
평가 러너는 질문마다 에이전트가 등록한 요청(request_id가 `AG-`로 시작)을 지운다.
