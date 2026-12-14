"""튜토리얼 .env에서 Auto Ontology용 upstream/.env를 만들고, 실습 DB에 읽기 전용 계정을 만든다 — 18장.

    python implementations/08_auto_ontology/make_env.py [--function-calling]

- 실습 DB(manufacturing)에 ao_reader 역할을 만들고 erp, mes, qms, cmms 네 스키마의 SELECT만 준다.
  Auto Ontology는 원천 DB에 SQL을 직접 실행하므로 쓰기 권한을 주지 않는다.
- LLM은 OPENAI_* 값을, 임베딩·리랭커는 EMBED_*·RERANK_* 값을 Auto Ontology의 네 가지 모델 역할에 넣는다.
  localhost 주소는 컨테이너 안에서 닿도록 host.docker.internal로 바꾼다.
- 비밀번호와 AUTH_SECRET은 새로 만든다. 이미 upstream/.env가 있으면 그 값을 재사용한다.
- --function-calling: chat 엔드포인트가 json_schema 구조화 출력을 지원하지 않을 때 켠다(P2).
- --compile: 의미 컴파일을 켠다(19장). 웹 UI의 Settings > Management에서 켜는 것과 같다.
  UI에서 한 번이라도 바꾸면 DB 값이 환경 변수보다 우선한다.
- --flag NAME: 기능 플래그를 하나 더 켠다(여러 번 쓸 수 있다). 예: --flag table_sql_attributes
  NAME에 _enabled를 붙여 대문자로 바꾼 환경 변수(TABLE_SQL_ATTRIBUTES_ENABLED=true)가 된다.
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import dotenv_values, load_dotenv  # noqa: E402
from psycopg import sql  # noqa: E402

load_dotenv(ROOT / ".env")
from common.database.db import connect  # noqa: E402

DIMS = {"bge-m3": 1024, "text-embedding-3-small": 1536, "text-embedding-3-large": 3072}
SCHEMAS = ("erp", "mes", "qms", "cmms")


def in_container(url: str) -> str:
    return re.sub(r"//(localhost|127\.0\.0\.1)([:/])", r"//host.docker.internal\2", url)


def setup_reader(password: str) -> None:
    with connect(autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'ao_reader'")
        verb = "ALTER" if cur.fetchone() else "CREATE"
        cur.execute(sql.SQL(verb + " ROLE ao_reader LOGIN PASSWORD {}").format(sql.Literal(password)))
        db = os.getenv("POSTGRES_DB", "manufacturing")
        cur.execute(f'GRANT CONNECT ON DATABASE "{db}" TO ao_reader')
        for s in SCHEMAS:
            cur.execute(f"GRANT USAGE ON SCHEMA {s} TO ao_reader")
            cur.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA {s} TO ao_reader")
    print("실습 DB에 읽기 전용 역할 ao_reader를 만들었습니다 (스키마:", ", ".join(SCHEMAS) + ")")


def main(function_calling: bool, compile_: bool = False, flags: tuple[str, ...] = ()) -> None:
    target = HERE / "upstream" / ".env"
    if not target.parent.exists():
        sys.exit("upstream/ 이 없습니다. README의 순서대로 v1.4.0을 먼저 내려받으세요.")
    old = dotenv_values(target) if target.exists() else {}
    keep = lambda k, n=24: old.get(k) or secrets.token_urlsafe(n)  # noqa: E731

    key = os.environ["OPENAI_API_KEY"]
    llm_base = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    model = "openai/" + os.getenv("OPENAI_MODEL", "gpt-6.1-terra")
    embed_model = os.getenv("EMBED_MODEL", "text-embedding-3-small")
    embed_base = in_container(os.getenv("EMBED_BASE_URL") or llm_base)
    dim = int(os.getenv("AO_EMBED_DIM") or DIMS.get(embed_model, 0))
    if not dim:
        sys.exit(f"{embed_model}의 차원을 모릅니다. .env에 AO_EMBED_DIM을 적어 주세요.")

    reader_pw = keep("AO_READER_PASSWORD")
    setup_reader(reader_pw)
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "manufacturing")
    app_port = os.getenv("AO_PORT", "3110")

    env = {
        # Auto Ontology 자체 DB (컨테이너 안에서만 쓴다)
        "POSTGRES_HOST": "postgres", "POSTGRES_PORT": "5432", "POSTGRES_USER": "postgres",
        "POSTGRES_PASSWORD": keep("POSTGRES_PASSWORD"), "POSTGRES_DATABASE": "auto_ontology",
        # 원천: 22장 실습 DB, 읽기 전용 계정
        "AO_READER_PASSWORD": reader_pw,
        "CONNECTION_STRINGS": f"postgresql://ao_reader:{reader_pw}@host.docker.internal:{pg_port}/{db}",
        # 모델 네 역할
        "DEFAULT_MODELS_API_KEY": key, "DEFAULT_MODELS_ENDPOINT": llm_base, "DEFAULT_MODELS_MODEL": model,
        "REASONING_API_KEY": key, "REASONING_ENDPOINT": llm_base, "REASONING_MODEL": model,
        "NON_REASONING_API_KEY": key, "NON_REASONING_ENDPOINT": llm_base, "NON_REASONING_MODEL": model,
        "EMBED_API_KEY": os.getenv("EMBED_API_KEY") or key, "EMBED_ENDPOINT": embed_base,
        "EMBED_MODEL": embed_model,
        # 튜토리얼 수정 (apply_patches.py)
        "OPENAI_STRIP_PROVIDER_PREFIX": "true", "EMBED_VECTOR_SIZE": str(dim),
        # 웹 앱과 관리자 계정
        "APP_URL": f"http://localhost:{app_port}", "AUTH_SECRET": keep("AUTH_SECRET", 32),
        "AUTO_ONTOLOGY_ADMIN_EMAIL": old.get("AUTO_ONTOLOGY_ADMIN_EMAIL") or "admin@example.com",
        "AUTO_ONTOLOGY_ADMIN_PASSWORD": keep("AUTO_ONTOLOGY_ADMIN_PASSWORD", 16),
        "AUTO_ONTOLOGY_MCP_PUBLIC_URL": "http://localhost:3003",
        "INGESTION_SERVICE_URL": "http://ingestion-service:3002",
        "PGADMIN_EMAIL": "admin@example.com", "PGADMIN_PASSWORD": keep("PGADMIN_PASSWORD", 16),
    }
    if os.getenv("RERANK_BASE_URL"):
        base = os.environ["RERANK_BASE_URL"].rstrip("/").removesuffix("/v1")
        env.update({"RERANK_ENDPOINT": in_container(base) + "/v1/rerank",
                    "RERANK_MODEL": os.getenv("RERANK_MODEL", ""),
                    "RERANK_API_KEY": os.getenv("RERANK_API_KEY") or "none"})
    else:
        print("주의: RERANK_BASE_URL이 없습니다. 브리지 테이블 SQL 속성 단계가 실패할 수 있습니다.")
    if function_calling:
        env["STRUCTURED_OUTPUT_METHOD"] = "function_calling"
    if compile_:
        env["SEMANTIC_COMPILATION_ENABLED"] = "true"
    for name in flags:
        env[name.upper().removesuffix("_ENABLED") + "_ENABLED"] = "true"

    target.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    os.chmod(target, 0o600)
    print(f"작성: {target.relative_to(ROOT)} (모델 {model}, 임베딩 {embed_model} {dim}차원,"
          f" 구조화 출력 {'tool calling' if function_calling else '기본'})")
    print(f"웹 UI: http://localhost:{app_port}  관리자 {env['AUTO_ONTOLOGY_ADMIN_EMAIL']}"
          " (비밀번호는 upstream/.env의 AUTO_ONTOLOGY_ADMIN_PASSWORD)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--function-calling", action="store_true")
    ap.add_argument("--compile", action="store_true")
    ap.add_argument("--flag", action="append", default=[], metavar="NAME")
    a = ap.parse_args()
    main(a.function_calling, a.compile, tuple(a.flag))
