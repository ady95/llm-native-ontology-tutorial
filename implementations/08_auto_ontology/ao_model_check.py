"""Auto Ontology 컨테이너 안에서 모델 연결을 점검한다 — 18장.

check_models.sh가 Auto Ontology 이미지로 이 스크립트를 실행한다. Auto Ontology 자신의 클라이언트 코드
(llm_invoke, embedding, rerank)를 그대로 불러 쓰므로, 실제 컴파일·답변과 같은 경로를 시험한다.

    python ao_model_check.py chat | structured | embed | rerank | ingest
"""
from __future__ import annotations

import json
import os
import sys
import time

from pydantic import BaseModel, Field


class Term(BaseModel):
    """테이블 하나를 대표하는 업무 용어."""
    name: str = Field(description="업무 용어 이름")
    synonyms: list[str] = Field(description="동의어")


def chat() -> dict:
    from auto_ontology.utils.llm_invoke import get_llm_client, invoke_text
    llm = get_llm_client()
    return {"model_sent": getattr(llm, "model_name", None),
            "answer": invoke_text(llm, "Reply with the single word: OK")[:40]}


def structured() -> dict:
    from langchain_core.messages import HumanMessage
    from auto_ontology.utils.llm_invoke import get_llm_client, invoke_with_structured_output
    llm = get_llm_client()
    msg = [HumanMessage("테이블 mes.equipment(equipment_id, line_id, equipment_type)의 업무 용어와 동의어 두 개를 정하라.")]
    r = invoke_with_structured_output(llm, msg, Term)
    return {"method": os.getenv("STRUCTURED_OUTPUT_METHOD") or "기본(json_schema)",
            "result": r.model_dump() if r else None}


def embed() -> dict:
    from auto_ontology.utils.embedding import embed_texts, get_embed_params
    p = get_embed_params()
    v = embed_texts(["설비 E-305의 정비 이력"], p, "query")[0]
    return {"model": p.model_name, "dimension": len(v) if v else None,
            "vector_size_setting": int(os.getenv("EMBED_VECTOR_SIZE", "2048"))}


def rerank() -> dict:
    from auto_ontology.utils.rerank import _ranking_url, _scores, get_rerank_kwargs
    kw = get_rerank_kwargs()
    docs = ["설비 정비 이력 테이블", "품질 검사 결과 테이블", "직원 명부"]
    s = _scores("정비 작업 기록", docs, url=_ranking_url(kw["rerank_invoke_url"]),
                model_name=kw["model_name"], api_key=kw["api_key"])
    return {"scores": [round(float(x), 3) for x in s]}


def vdb_write() -> dict:
    """새 컬렉션(테이블)에 임베딩 한 건을 쓴다. 테이블을 처음 만들 때 EMBED_VECTOR_SIZE가 차원이 된다."""
    import psycopg
    from auto_ontology.utils.embedding import embed_texts, get_embed_params
    from auto_ontology.vdb.postgres import PostgresVDB
    e = os.environ
    conn = (f"postgresql://{e['POSTGRES_USER']}:{e['POSTGRES_PASSWORD']}@{e['POSTGRES_HOST']}:"
            f"{e['POSTGRES_PORT']}/{e['POSTGRES_DATABASE']}")
    table = "tutorial_dim_test"
    text = "설비 E-305의 정비 이력"
    v = embed_texts([text], get_embed_params(), "passage")[0]
    vdb = PostgresVDB(connection_string=conn, collection_name=table)
    try:
        n = vdb.write_to_index([{"text": text, "document_type": "test",
                                 "metadata": {"embedding": v, "database_name": "test"}}])
        out = {"ok": True, "written": n}
    except Exception as ex:  # noqa: BLE001
        out = {"ok": False, "error": f"{type(ex).__name__}: {str(ex).splitlines()[0][:200]}"}
    finally:
        vdb.close()
        with psycopg.connect(conn, autocommit=True) as c:
            c.execute(f"DROP TABLE IF EXISTS public.{table}")
    out.update({"embedding_dim": len(v), "vector_size_setting": vdb.vector_size})
    return out


def ingest() -> dict:
    """카탈로그 수집 한 번. EMBED_VECTOR_SIZE를 바꿔 실행하면 차원 불일치를 재현할 수 있다."""
    from auto_ontology.connectors.registry import get_connectors
    from auto_ontology.ingestion_service.ingest import run_ingest
    t = time.perf_counter()
    try:
        for c in get_connectors():
            run_ingest(c)
        return {"ok": True, "seconds": round(time.perf_counter() - t, 1)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}


if __name__ == "__main__":
    name = sys.argv[1]
    try:
        out = globals()[name]()
    except Exception as e:  # noqa: BLE001
        out = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
    print("RESULT", name, json.dumps(out, ensure_ascii=False))
