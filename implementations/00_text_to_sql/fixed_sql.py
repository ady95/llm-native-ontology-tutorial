"""B0 고정 SQL: 사람이 규칙 문서를 읽고 질문마다 미리 쓴 SQL — 23장.

LLM을 쓰지 않는다. 질문 문장으로 질문 ID를 찾아 정해 둔 SQL을 실행하고, 결과 행을 그대로 답으로 쓴다.
Text-to-SQL(text_to_sql.py)과 섞지 않고 따로 기록한다. 이 SQL에는 사람이 문서에서 옮긴 규칙이 들어 있다.
  - 공장 코드 대응: MES PT/GM/CW = ERP F100/F200/F300
  - 공식 불량률(v2): 유효한 최초 검사 중 불합격 비율, 검사 5건 미만 설비 제외
  - 설비-자산 연결: ERP 자산명의 '(E-xxx)'와 사용 중(ACTIVE) 자산. MES erp_asset_no는 비었거나 옛 값이 있다
  - 승인 규정(v2): 300만 원 이상 승인 필수, 라인 정지 긴급 정비는 완료 후 24시간 안에 사후 승인
문서 질문(Level 1)과 업무 실행(Level 6)에는 고정 SQL이 없다.
"""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import yaml

from common.database.db import connect

ROOT = Path(__file__).resolve().parents[2]

PLANT = "(VALUES ('PT', 'F100'), ('GM', 'F200'), ('CW', 'F300')) AS m(mes_code, erp_code)"
ASSET_EQ = "substring(a.asset_name from '[(](E-[0-9]+)')"
NOV = "BETWEEN '2026-11-01' AND '2026-11-30 23:59:59'"
OFFICIAL = f"""
  SELECT pe.equipment_id, i.result FROM qms.inspection i
  JOIN mes.production_event pe ON pe.lot_no = i.lot_no
  WHERE i.is_valid AND NOT i.is_reinspection AND i.inspected_at {NOV}"""

FIXED = {
    "Q-L2-01": f"""
SELECT DISTINCT {ASSET_EQ} AS equipment_id FROM cmms.equipment_component c
JOIN erp.asset a USING (asset_id)
WHERE c.part_no = 'SM-200' AND a.status = 'ACTIVE' AND a.factory_code = 'F100'
  AND {ASSET_EQ} <> 'E-101'
ORDER BY 1""",
    "Q-L2-02": f"""
SELECT e.equipment_id, a.asset_id FROM mes.equipment e
JOIN erp.asset a ON {ASSET_EQ} = e.equipment_id AND a.status = 'ACTIVE'
WHERE e.line_id = 'L-10' ORDER BY 1""",
    "Q-L3-01": f"""
SELECT m.erp_code AS factory, COUNT(*) AS inspections,
       ROUND(100.0 * COUNT(*) FILTER (WHERE o.result = 'FAIL') / COUNT(*), 2) AS official_rate_pct
FROM ({OFFICIAL}) o
JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
JOIN {PLANT} ON m.mes_code = l.plant_code
GROUP BY 1 ORDER BY 1""",
    "Q-L3-02": f"""
SELECT SUM(p.qty_produced) AS total_qty FROM mes.production_event p
JOIN mes.equipment e USING (equipment_id) JOIN mes.line l USING (line_id)
WHERE l.plant_code = 'PT' AND p.started_at {NOV}""",
    "Q-L4-01": f"""
SELECT equipment_id, COUNT(*) AS inspections,
       ROUND(1.0 * COUNT(*) FILTER (WHERE result = 'FAIL') / COUNT(*), 3) AS official_rate
FROM ({OFFICIAL}) o
GROUP BY 1 HAVING COUNT(*) >= 5 ORDER BY 3 DESC, 1 LIMIT 3""",
    "Q-L4-02": f"""
(SELECT '공식 불량률(유효 최초 검사 기준)' AS basis, equipment_id,
        ROUND(1.0 * COUNT(*) FILTER (WHERE result = 'FAIL') / COUNT(*), 3) AS rate
 FROM ({OFFICIAL}) o GROUP BY 2 HAVING COUNT(*) >= 5 ORDER BY 3 DESC, 2 LIMIT 1)
UNION ALL
(SELECT '현장 불량률(현장 집계 불량 수량/생산 수량)', equipment_id,
        ROUND(1.0 * SUM(qty_defect_reported) / SUM(qty_produced), 3)
 FROM mes.production_event WHERE started_at {NOV} GROUP BY 2 ORDER BY 3 DESC, 2 LIMIT 1)""",
    "Q-L5-01": f"""
WITH r AS (
  SELECT equipment_id, 1.0 * COUNT(*) FILTER (WHERE result = 'FAIL') / COUNT(*) AS official_rate
  FROM ({OFFICIAL}) o GROUP BY 1 HAVING COUNT(*) >= 5)
SELECT r.equipment_id, ROUND(r.official_rate, 3) AS official_rate, a.asset_id AS current_asset,
       MAX(mo.completed_at) FILTER (WHERE mo.order_type = 'PM')::date AS last_pm
FROM r JOIN erp.asset a ON {ASSET_EQ} = r.equipment_id AND a.status = 'ACTIVE'
LEFT JOIN cmms.maintenance_order mo ON mo.asset_id = a.asset_id
GROUP BY 1, 2, 3 ORDER BY 2 DESC, 1 LIMIT 3""",
    "Q-L5-02": """
SELECT order_id, cost_krw, line_stopped, approved_by, approved_at, completed_at FROM cmms.maintenance_order
WHERE requested_at >= '2026-10-01' AND cost_krw >= 3000000
  AND (approved_by IS NULL OR approved_by = ''
       OR (line_stopped AND approved_at > completed_at + interval '24 hours'))
ORDER BY 1""",
}


@lru_cache
def question_ids() -> dict[str, str]:
    qs = yaml.safe_load((ROOT / "benchmark/questions/seed_v0.yaml").read_text(encoding="utf-8"))["questions"]
    return {q["question"]: q["id"] for q in qs}


def as_text(cols: list[str], rows: list) -> str:
    """채점기가 읽을 수 있게 한 줄에 한 행씩 쓴다. _pct 열에는 %를 붙인다."""
    return "\n".join(" | ".join(f"{c}: {v}{'%' if c.endswith('_pct') else ''}" for c, v in zip(cols, r))
                     for r in rows)


class FixedSQL:
    def answer(self, question: str, actor: str | None = None) -> dict:
        t0 = time.perf_counter()
        qid = question_ids().get(question, "")
        sql = FIXED.get(qid)
        if sql is None:
            text = "(고정 SQL 없음: 문서나 실행 도구가 필요한 질문)"
        else:
            with connect() as conn, conn.cursor() as cur:
                cur.execute(sql)
                text = as_text([d.name for d in cur.description], cur.fetchall())
        return {"answer": text, "sql": [sql] if sql else [], "actions": [],
                "tool_calls": int(sql is not None), "llm_calls": 0,
                "input_tokens": 0, "output_tokens": 0,
                "latency_s": round(time.perf_counter() - t0, 3)}
