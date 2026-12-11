"""생성 문서를 청킹·임베딩해 PostgreSQL(pgvector)의 rag.chunks에 색인한다.

    python implementations/01_basic_rag/index.py
"""
import time

from common.retrieval import build_index, chunk_documents

if __name__ == "__main__":
    t0 = time.perf_counter()
    chunks = chunk_documents()
    docs = len({c.doc_path for c in chunks})
    build_index(chunks)
    print(f"문서 {docs}개 → 청크 {len(chunks)}개 색인 완료 ({time.perf_counter() - t0:.1f}초)")
