# 01_basic_rag

B1. Basic RAG와 개선판(Hybrid Search + Reranking) — 책 06장

| 파일 | 내용 |
|---|---|
| index.py | 문서 26개를 절 단위 청크로 나눠 임베딩하고 pgvector(rag.chunks)에 저장 |
| rag.py | `RAG(mode="basic")` 벡터 검색 상위 5개, `RAG(mode="advanced")` 벡터+BM25 → RRF → 리랭킹 |

검색 로직은 `common/retrieval.py`에 있으며 B3 에이전트도 같은 검색기를 쓴다.

```bash
pip install -e ".[agent]"
python implementations/01_basic_rag/index.py
python -m benchmark.runners.run_seed --system b1 --runs 3
python -m benchmark.runners.run_seed --system b1-adv --runs 3
```

필요한 환경 변수: `OPENAI_API_KEY`, `OPENAI_MODEL`, `EMBED_MODEL` (선택: `OPENAI_BASE_URL`, `EMBED_BASE_URL`, `RERANK_BASE_URL`). `.env.example` 참고.
