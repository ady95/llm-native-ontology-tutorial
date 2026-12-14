"""B0 Text-to-SQL: 스키마와 예시 행만 보고 LLM이 SQL을 만든다 — 23장.

    from text_to_sql import TextToSQL
    TextToSQL().answer("지난달 평택공장의 총 생산 수량은?")

흐름은 세 단계다.
  1. SQL 생성   스키마(테이블·컬럼·타입)와 테이블마다 예시 행 3개를 프롬프트에 넣는다.
  2. 실행       읽기 전용, 15초 제한, 최대 50행. 오류가 나면 오류 메시지를 돌려주고 다시 쓰게 한다(최대 3회).
  3. 답 작성    질문, SQL, 결과 행을 주고 한국어로 답하게 한다.

문서 검색, 용어 정의, 업무 규칙은 주지 않는다. 온톨로지도 문서도 없는 데이터 질의 기준선이다.
"""
from __future__ import annotations

import re
import time
from functools import lru_cache

from common.database.db import connect
from common.llm.client import chat_client, chat_model

BUSINESS_SCHEMAS = ("erp", "mes", "qms", "cmms")
MAX_ROWS = 50
MAX_ATTEMPTS = 3

SQL_SYSTEM = """당신은 PostgreSQL 전문가입니다. AI Manufacturing Corp.의 업무 데이터베이스 스키마를 보고
질문에 답할 SELECT 문 하나를 ```sql 코드 블록으로 쓰세요. 설명은 짧게 해도 됩니다.
오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다.

[스키마와 예시 행]
{schema}"""

ANSWER_SYSTEM = """당신은 AI Manufacturing Corp.의 데이터 분석 어시스턴트입니다.
질문, 실행한 SQL, 결과 행을 보고 한국어로 답하세요. 결과에 있는 값만 근거로 쓰고,
결과로 답할 수 없으면 그렇다고 말하세요. 비율은 백분율(%)로 쓰고, 설비 ID와 자산번호는 그대로 적으세요."""


@lru_cache
def schema_text(samples: int = 3) -> str:
    """테이블마다 'schema.table(col type, ...)'과 예시 행을 쓴다."""
    out = []
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT table_schema, table_name, string_agg(column_name || ' ' || data_type, ', '
                              ORDER BY ordinal_position)
                       FROM information_schema.columns WHERE table_schema = ANY(%s)
                         AND table_name <> 'maintenance_request'
                       GROUP BY 1, 2 ORDER BY 1, 2""", (list(BUSINESS_SCHEMAS),))
        tables = cur.fetchall()
        for s, t, cols in tables:
            out.append(f"{s}.{t}({cols})")
            if samples:
                cur.execute(f'SELECT * FROM "{s}"."{t}" ORDER BY 1 LIMIT {int(samples)}')
                out += ["  예: " + " | ".join(str(v) for v in r) for r in cur.fetchall()]
    return "\n".join(out)


def extract_sql(text: str) -> str:
    m = re.search(r"`{3}(?:sql)?\s*(.*?)`{3}", text, re.S | re.I)   # 코드 블록 안의 SQL
    return (m.group(1) if m else text).strip().rstrip(";")


def run_sql(query: str) -> tuple[str, bool]:
    """(결과 텍스트, 성공 여부)."""
    if not query.lower().lstrip("( \n").startswith(("select", "with")):
        return "오류: SELECT 또는 WITH로 시작하는 조회만 실행할 수 있습니다.", False
    try:
        with connect() as conn:
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute("SET statement_timeout = '15s'")
                cur.execute(query)
                cols = [d.name for d in cur.description]
                rows = cur.fetchmany(MAX_ROWS + 1)
    except Exception as e:  # noqa: BLE001 - 오류 내용을 LLM에게 돌려준다
        return f"SQL 오류: {e}".strip(), False
    lines = ["\t".join(cols)] + ["\t".join(str(v) for v in r) for r in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        lines.append(f"... ({MAX_ROWS}행까지만 표시)")
    return "\n".join(lines), True


class TextToSQL:
    def __init__(self, samples: int = 3):
        self.samples = samples

    def _chat(self, messages: list, usage: list) -> str:
        resp = chat_client().chat.completions.create(model=chat_model(), messages=messages)
        usage.append(resp.usage)
        return resp.choices[0].message.content or ""

    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        usage: list = []
        msgs = [{"role": "system", "content": SQL_SYSTEM.format(schema=schema_text(self.samples))},
                {"role": "user", "content": question}]
        sqls, result, ok = [], "", False
        for _ in range(MAX_ATTEMPTS):
            reply = self._chat(msgs, usage)
            sql = extract_sql(reply)
            sqls.append(sql)
            result, ok = run_sql(sql)
            if ok:
                break
            msgs += [{"role": "assistant", "content": reply},
                     {"role": "user", "content": f"{result}\n오류를 고친 SELECT 문을 다시 쓰세요."}]
        user = f"[질문]\n{question}\n\n[SQL]\n{sqls[-1]}\n\n[결과]\n{result}"
        text = self._chat([{"role": "system", "content": ANSWER_SYSTEM},
                           {"role": "user", "content": user}], usage)
        return {"answer": text, "sql": sqls, "sql_ok": ok, "actions": [],
                "tool_calls": len(sqls), "llm_calls": len(usage),
                "input_tokens": sum(u.prompt_tokens for u in usage if u),
                "output_tokens": sum(u.completion_tokens for u in usage if u),
                "latency_s": round(time.perf_counter() - t0, 2)}
