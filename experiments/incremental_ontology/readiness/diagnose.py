"""데이터 준비도 진단 (37장). 온톨로지를 만들기 전에 데이터가 무엇을 말해 주는지 단계별로 본다.

    python experiments/incremental_ontology/readiness/diagnose.py                       # 전체 단계
    python experiments/incremental_ontology/readiness/diagnose.py --out experiments/incremental_ontology/results/readiness.json

단계 (입력이 하나씩 늘어난다)
    S0 카탈로그     DB가 스스로 말하는 것: 테이블, 선언된 외래 키, 열 주석, 빈 값
    S1 연결 선언    links.yaml: 열이 어디를 가리키는지(빈 값, 대상 없음, 쓰지 않는 대상), 묶음 구성의 빠짐(의심)
    S2 규칙 문서    정비 승인 규정(R-04)을 문서 한 판만 보고 적용할 때와 버전대로 적용할 때 (ontology_core 규칙 정의)
    S3 실행 시점    데이터의 결함이 아니라 행동할 때만 문제가 되는 상태 (열린 정비 요청)
    S1m 매핑 이후   S1의 묶음 검사를 30장 의미 계층의 설비-자산 연결로 다시 한다 (비교용)

이 스크립트는 데이터셋의 이상 목록(anomalies.json)을 읽지 않는다. 대조는 score.py가 따로 한다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from common.database.db import connect  # noqa: E402

HERE = Path(__file__).resolve().parent
SCHEMAS = ("erp", "mes", "qms", "cmms")
AS_OF = datetime(2026, 11, 30, 23, 0)


def q(cur, sql: str, args: tuple = ()) -> list[tuple]:
    cur.execute(sql, args or None)
    return cur.fetchall()


def finding(check: str, key: str, detail: str = "", **extra) -> dict:
    return {"check": check, "key": key, "detail": detail, **extra}


# ---------- S0 카탈로그 ----------
def s0_catalog(cur) -> dict:
    cols = q(cur, """
        SELECT c.table_schema, c.table_name, c.column_name, c.data_type,
               col_description(format('%%I.%%I', c.table_schema, c.table_name)::regclass, c.ordinal_position)
        FROM information_schema.columns c JOIN information_schema.tables t
          ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
        WHERE c.table_schema = ANY(%s) ORDER BY 1, 2, c.ordinal_position""", (list(SCHEMAS),))
    fks = q(cur, """
        SELECT n1.nspname, c1.relname, n2.nspname, c2.relname
        FROM pg_constraint k
        JOIN pg_class c1 ON c1.oid = k.conrelid JOIN pg_namespace n1 ON n1.oid = c1.relnamespace
        JOIN pg_class c2 ON c2.oid = k.confrelid JOIN pg_namespace n2 ON n2.oid = c2.relnamespace
        WHERE k.contype = 'f' AND n1.nspname = ANY(%s)""", (list(SCHEMAS),))
    blanks = []
    for s, t, c, typ, _ in cols:
        cond = f"{c} IS NULL" + (f" OR {c} = ''" if typ == "text" else "")
        n, total = q(cur, f"SELECT count(*) FILTER (WHERE {cond}), count(*) FROM {s}.{t}")[0]
        if n:
            blanks.append({"column": f"{s}.{t}.{c}", "blank": n, "rows": total})
    tables = sorted({(s, t) for s, t, *_ in cols})
    return {
        "tables": len(tables),
        "columns": len(cols),
        "column_comments": sum(1 for *_, d in cols if d),
        "foreign_keys": len(fks),
        "foreign_keys_across_systems": sum(1 for a, _, b, _ in fks if a != b),
        "columns_with_blanks": blanks,
    }


# ---------- S1 연결 선언 ----------
def _col(ref: str) -> tuple[str, str]:
    table, col = ref.rsplit(".", 1)
    return table, col


def s1_links(cur, spec: dict) -> tuple[list[dict], list[dict]]:
    summary, findings = [], []
    for ln in spec["links"]:
        ft, fc = _col(ln["from"])
        tt, tc = _col(ln["to"])
        key = ln["key"]
        rows = q(cur, f"""
            SELECT f.{key}::text, f.{fc}::text,
                   EXISTS (SELECT 1 FROM {tt} t WHERE t.{tc} = f.{fc}),
                   EXISTS (SELECT 1 FROM {tt} t WHERE t.{tc} = f.{fc} AND ({ln.get('active', 'TRUE')}))
            FROM {ft} f""")
        blank = [(k, v) for k, v, *_ in rows if v in (None, "")]
        orphan = [(k, v) for k, v, ok, _ in rows if v not in (None, "") and not ok]
        inactive = [(k, v) for k, v, ok, act in rows if ok and not act]
        s = {"id": ln["id"], "name": ln["name"], "rows": len(rows),
             "blank": len(blank), "orphan": len(orphan), "inactive": len(inactive),
             "distinct_orphan_values": len({v for _, v in orphan})}
        if not ln.get("optional"):
            findings += [finding(f"{ln['id']}:blank", k) for k, _ in blank]
        findings += [finding(f"{ln['id']}:inactive", k, v) for k, v in inactive]
        filled = len(rows) - len(blank)
        if orphan and len(orphan) <= filled / 2:
            findings += [finding(f"{ln['id']}:orphan", k, v) for k, v in orphan]
        elif orphan:  # 값 절반 이상이 대상에 없다: 몇 행의 결함이 아니라 코드 체계가 다른 것
            s["code_system_mismatch"] = sorted({v for _, v in orphan})
            findings.append(finding(f"{ln['id']}:code_system", ln["from"], ", ".join(s["code_system_mismatch"])))
        if ln.get("reverse"):
            unref = q(cur, f"""
                SELECT t.{tc}::text FROM {tt} t
                WHERE ({ln.get('active', 'TRUE')})
                  AND NOT EXISTS (SELECT 1 FROM {ft} f WHERE f.{fc} = t.{tc}) ORDER BY 1""")
            s["unreferenced_targets"] = len(unref)
            findings += [finding(f"{ln['id']}:unreferenced", v) for (v,) in unref]
        summary.append(s)
    return summary, findings


def group_check(cur, g: dict, members_sql: str, items_sql: str, tag: str) -> tuple[dict, list[dict]]:
    members = dict(q(cur, members_sql))
    items = defaultdict(set)
    for m, it in q(cur, items_sql):
        if m in members:
            items[m].add(it)
    by_grp = defaultdict(list)
    for m, grp in members.items():
        by_grp[grp].append(m)
    findings, uncovered = [], sorted(m for m in members if not items[m])
    for grp, ms in by_grp.items():
        covered = [m for m in ms if items[m]]
        if not covered:
            continue
        cnt = Counter(it for m in covered for it in items[m])
        usual = {it for it, n in cnt.items() if n / len(covered) >= g["share"]}
        for m in covered:
            for it in sorted(usual - items[m]):
                findings.append(finding(f"{g['id']}:{tag}", m, it, group=grp,
                                        share=round(cnt[it] / len(covered), 3)))
    return {"id": g["id"], "variant": tag, "members": len(members), "uncovered": len(uncovered),
            "uncovered_members": uncovered, "suspects": len(findings)}, findings


# ---------- S2 규칙 문서 ----------
NAIVE = """
SELECT order_id FROM cmms.maintenance_order
WHERE cost_krw >= %s AND COALESCE(approved_by, '') = ''
ORDER BY 1"""


def s2_rules(cur) -> tuple[list[dict], list[dict]]:
    from ontology_core.loader import load
    from ontology_core.rule import evaluate
    summary, findings = [], []
    for label, threshold in (("v1 문서만 (500만 원)", 5_000_000), ("v2 문서만 (300만 원)", 3_000_000)):
        rows = [r for (r,) in q(cur, NAIVE, (threshold,))]
        tag = "R-04:" + label.split()[0]
        summary.append({"variant": label, "flagged": len(rows)})
        findings += [finding(tag, r) for r in rows]
    onto = load(level=5)
    found, checked = evaluate(onto, "MaintenanceOrder", AS_OF, only="R-04")
    viol = [f for f in found if f.outcome == "violation"]
    summary.append({"variant": "버전대로 (ontology_core R-04)", "flagged": len(viol), "checked": checked})
    findings += [finding("R-04:versioned", f.key, f"{f.rule} v{f.version} {f.detail or ''}") for f in viol]
    return summary, findings


# ---------- S3 실행 시점 ----------
def s3_runtime(cur) -> tuple[dict, list[dict]]:
    rows = q(cur, """
        SELECT r.request_id, r.asset_id, r.status FROM cmms.maintenance_request r
        WHERE r.status IN ('OPEN', 'APPROVED') ORDER BY 1""")
    return ({"open_requests": len(rows)},
            [finding("open_request", rid, f"{asset} {st}") for rid, asset, st in rows])


# ---------- S1m 매핑 이후 ----------
def s1m_mapped(cur, g: dict) -> tuple[dict, list[dict]]:
    from ontology_core.loader import load
    from ontology_core.semantic import pairs_sql
    onto = load(level=3)
    cur_asset = pairs_sql(onto, "equipment_current_asset")
    comp = pairs_sql(onto, "asset_has_component")
    items = f"""
        SELECT ea.source AS member, ac.target AS item
        FROM ({cur_asset}) ea JOIN ({comp}) ac ON ac.source = ea.target"""
    return group_check(cur, g, g["members"], items, "mapped")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--links", default=str(HERE / "links.yaml"))
    ap.add_argument("--out")
    args = ap.parse_args()
    spec = yaml.safe_load(Path(args.links).read_text(encoding="utf-8"))
    res: dict = {"as_of": AS_OF.isoformat(), "stages": {}}
    with connect() as conn, conn.cursor() as cur:
        res["stages"]["S0"] = {"summary": s0_catalog(cur), "findings": []}
        links, lf = s1_links(cur, spec)
        groups, gf = [], []
        for g in spec.get("groups", []):
            s, f = group_check(cur, g, g["members"], g["items"], "declared")
            groups.append(s)
            gf += f
        res["stages"]["S1"] = {"summary": {"links": links, "groups": groups}, "findings": lf + gf}
        rs, rf = s2_rules(cur)
        res["stages"]["S2"] = {"summary": rs, "findings": rf}
        s3, f3 = s3_runtime(cur)
        res["stages"]["S3"] = {"summary": s3, "findings": f3}
        mg, mf = s1m_mapped(cur, spec["groups"][0])
        res["stages"]["S1m"] = {"summary": mg, "findings": mf}
    print(render(res))
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    return 0


def render(res: dict) -> str:
    st = res["stages"]
    s0 = st["S0"]["summary"]
    out = ["[S0 카탈로그]",
           f"  테이블 {s0['tables']}, 열 {s0['columns']}, 열 주석 {s0['column_comments']}",
           f"  외래 키 {s0['foreign_keys']} (시스템을 넘는 것 {s0['foreign_keys_across_systems']})",
           "  빈 값이 있는 열: " + ", ".join(f"{b['column']} {b['blank']}/{b['rows']}" for b in s0["columns_with_blanks"]),
           "[S1 연결 선언]"]
    for s in st["S1"]["summary"]["links"]:
        extra = f", 거꾸로 참조 없는 대상 {s['unreferenced_targets']}" if "unreferenced_targets" in s else ""
        code = f"  <- 코드 체계가 다름: {', '.join(s['code_system_mismatch'])}" if "code_system_mismatch" in s else ""
        out.append(f"  {s['id']}: 행 {s['rows']}, 빈 값 {s['blank']}, 대상 없음 {s['orphan']}, "
                   f"쓰지 않는 대상 {s['inactive']}{extra}{code}")
    for g in st["S1"]["summary"]["groups"] + [st["S1m"]["summary"]]:
        out.append(f"  묶음 {g['id']} ({g['variant']}): 구성원 {g['members']}, 확인 못 함 {g['uncovered']}, 의심 {g['suspects']}")
    out.append("  의심: " + ", ".join(f"{f['key']} {f['detail']}" for f in st["S1"]["findings"] if ":declared" in f["check"]))
    out.append("  의심 (매핑 이후): " + ", ".join(f"{f['key']} {f['detail']}" for f in st["S1m"]["findings"]))
    out.append("[S2 규칙 문서]")
    for s in st["S2"]["summary"]:
        out.append(f"  {s['variant']}: {s['flagged']}건")
    out.append(f"[S3 실행 시점] 열린(또는 승인된) 정비 요청 {st['S3']['summary']['open_requests']}건")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
