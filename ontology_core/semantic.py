"""MVO-3 의미 계층(Semantic Layer): 매핑 정의로 sem 스키마의 뷰를 만들고, 데이터 위에서 검사하고, 식별자를 해석한다 (30장).

    python -m ontology_core.semantic --sql             # 만들 SQL만 출력 (DB 불필요)
    python -m ontology_core.semantic --apply           # sem 스키마를 지우고 다시 만든다
    python -m ontology_core.semantic --check           # 키 중복, 관계 개수, 필수 관계, 끊긴 참조, 출처 대조. 오류면 종료 코드 1
    python -m ontology_core.semantic --resolve E-305   # 식별자 하나를 공식 정의대로 풀어 보여 준다

뷰 규칙
    개념        sem.<개념>        원천 테이블에서 key와 columns만 내보낸다. 하위 개념은 상위 개념 뷰를 filter로 거른다
    N:1, 1:1    개념 뷰의 열      출발 개념 뷰에 도착 개념의 키를 열로 붙인다 (예: sem.equipment.current_asset_id)
    1:N, N:M    sem.<관계 ID>     (출발 키, 도착 키) 짝 목록
    코드 대응표  sem.code_<ID>     (from_code, to_code)
"""
from __future__ import annotations

import argparse
import re
import sys

from ontology_core.loader import load
from ontology_core.model import Ontology

SCHEMA = "sem"
SAMPLE = 5


def view_name(cid: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", cid).lower()


def _depth(onto: Ontology, cid: str) -> int:
    d, cur = 0, onto.concepts[cid].parent
    while cur:
        d, cur = d + 1, onto.concepts[cur].parent
    return d


def pairs_sql(onto: Ontology, rid: str) -> str:
    """관계 매핑을 (source, target) 짝을 돌려주는 SELECT로 바꾼다."""
    m, r = onto.relationship_maps[rid], onto.relationships[rid]
    if m.fk:
        base = onto.base_table(r.source)
        return f"SELECT {base.key} AS source, {m.fk} AS target FROM {base.table}"
    return m.sql.strip()


def keys(onto: Ontology, rid: str) -> tuple[str, str]:
    r = onto.relationships[rid]
    s, t = onto.base_table(r.source).key, onto.base_table(r.target).key
    return (s, t) if s != t else (f"source_{s}", f"target_{t}")


def compile_views(onto: Ontology) -> list[tuple[str, str]]:
    """(뷰 이름, CREATE VIEW 문) 목록. 코드 대응표 → 개념(상위부터) → 짝 목록 순서로 만든다."""
    out = []
    for cm in onto.code_maps.values():
        values = ", ".join(f"('{a}', '{b}')" for a, b in cm.pairs.items())
        out.append((f"code_{cm.id}", f"SELECT * FROM (VALUES {values}) AS t(from_code, to_code)"))

    cols_of = {}
    for cid in sorted(onto.concept_maps, key=lambda c: (_depth(onto, c), c)):
        m = onto.concept_maps[cid]
        rels = [onto.relationship_maps[rid] for rid, r in onto.relationships.items()
                if r.source == cid and rid in onto.relationship_maps and onto.relationship_maps[rid].column]
        if m.table:
            select = [f"t.{m.key}"] + [f"t.{m.source_column(c)}" + (f" AS {c}" if c in m.rename else "")
                                       for c in m.columns]
            names = [m.key, *m.columns]
            src = f"{m.table} t"
        else:
            parent = onto.concepts[cid].parent
            select, names = ["t.*"], list(cols_of[parent])
            src = f"{SCHEMA}.{view_name(parent)} t"
        key = onto.base_table(cid).key
        joins = []
        for i, rm in enumerate(rels):
            if rm.column in names:
                raise ValueError(f"{cid}: 열 이름 {rm.column}이(가) 겹칩니다 (관계 {rm.relationship})")
            names.append(rm.column)
            if rm.fk and m.table:  # 같은 테이블의 열이면 조인 없이 바로 내보낸다
                select.append(f"t.{rm.fk}" if rm.fk == rm.column else f"t.{rm.fk} AS {rm.column}")
                continue
            select.append(f"r{i}.target AS {rm.column}")
            joins.append(f"LEFT JOIN ({pairs_sql(onto, rm.relationship)}) r{i} ON r{i}.source = t.{key}")
        sql = f"SELECT {', '.join(select)}\nFROM {src}" + "".join(f"\n{j}" for j in joins)
        if m.filter:
            sql += f"\nWHERE {m.filter}"
        cols_of[cid] = names
        out.append((view_name(cid), sql))

    for rid, rm in onto.relationship_maps.items():
        if rm.column:
            continue
        s, t = keys(onto, rid)
        out.append((rid, f"SELECT source AS {s}, target AS {t}\nFROM ({pairs_sql(onto, rid)}) x WHERE target IS NOT NULL"))
    return out


def _comment(text: str) -> str:
    return text.replace("'", "''")


def ddl(onto: Ontology) -> list[str]:
    stmts = [f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE", f"CREATE SCHEMA {SCHEMA}"]
    for name, sql in compile_views(onto):
        stmts.append(f"CREATE VIEW {SCHEMA}.{name} AS\n{sql}")
    # 뷰와 열에 정의를 주석으로 남긴다. list_tables와 데이터 카탈로그가 그대로 읽는다.
    for cid in onto.concept_maps:
        c = onto.concepts[cid]
        stmts.append(f"COMMENT ON VIEW {SCHEMA}.{view_name(cid)} IS '{_comment(f'{c.name}({cid}): {c.definition}')}'")
    for rid, rm in onto.relationship_maps.items():
        r = onto.relationships[rid]
        text = _comment(f"{r.name} [{r.cardinality}]. {rm.rule}")
        if rm.column:
            stmts.append(f"COMMENT ON COLUMN {SCHEMA}.{view_name(r.source)}.{rm.column} IS '{text}'")
        else:
            stmts.append(f"COMMENT ON VIEW {SCHEMA}.{rid} IS '{text}'")
    for cm in onto.code_maps.values():
        stmts.append(f"COMMENT ON VIEW {SCHEMA}.code_{cm.id} IS "
                     f"'{_comment(f'{cm.name} 대응표: {cm.from_system} 코드 → {cm.to_system} 코드')}'")
    return stmts


def apply(onto: Ontology) -> int:
    from common.database.db import connect
    stmts = ddl(onto)
    with connect() as conn, conn.cursor() as cur:
        for s in stmts:
            cur.execute(s)
        conn.commit()
    return sum(s.startswith("CREATE VIEW") for s in stmts)


# ---------- 데이터 위 검사 ----------

def _one(cur, sql: str, args=()):
    cur.execute(sql, args)
    return cur.fetchone()


def _all(cur, sql: str, args=()):
    cur.execute(sql, args)
    return cur.fetchall()


def check(onto: Ontology) -> tuple[list[str], int]:
    """sem 뷰가 정의와 맞는지 데이터로 확인한다. (보고 줄, 오류 수)"""
    from common.database.db import connect
    lines, errors = [], 0
    with connect() as conn, conn.cursor() as cur:
        # 원천 열: sem 뷰는 만들 때의 열을 내부 번호로 기억해서, 원천 열 이름이 바뀌어도 뷰는 계속 동작한다.
        # 그래서 뷰만 검사하면 다음 --apply 때에야 깨진다. 매핑이 가리키는 원천 열이 지금 있는지 따로 본다 (39장).
        lines.append("[원천 열]")
        for cid, m in onto.concept_maps.items():
            if not m.table:
                continue
            schema, table = m.table.split(".")
            have = {c for (c,) in _all(cur, "SELECT column_name FROM information_schema.columns "
                                             "WHERE table_schema = %s AND table_name = %s", (schema, table))}
            need = [m.key, *([m.label] if m.label else []), *(m.source_column(c) for c in m.columns)]
            if missing := [c for c in need if c not in have]:
                errors += 1
                lines.append(f"  오류 {cid} ({m.table}): 원천에 없는 열 {', '.join(missing)}")
        lines.append(f"  매핑한 원천 테이블 {sum(bool(m.table) for m in onto.concept_maps.values())}개 확인")
        lines.append("[개념]")
        for cid in onto.concept_maps:
            v, key = view_name(cid), onto.base_table(cid).key
            n, distinct, nulls = _one(cur, f"SELECT count(*), count(DISTINCT {key}), count(*) - count({key}) "
                                           f"FROM {SCHEMA}.{v}")
            bad = n - distinct + nulls
            errors += bad > 0
            lines.append(f"  {'오류' if bad else 'OK':<4} {SCHEMA}.{v}: {n}행" + (f", 키 중복·누락 {bad}" if bad else ""))

        lines.append("[관계]")
        for rid, rm in onto.relationship_maps.items():
            r = onto.relationships[rid]
            pairs = f"(SELECT * FROM ({pairs_sql(onto, rid)}) x WHERE target IS NOT NULL)"
            sv, tv = view_name(r.source), view_name(r.target)
            skey, tkey = onto.base_table(r.source).key, onto.base_table(r.target).key
            problems = []
            if r.cardinality in ("N:1", "1:1"):
                (dup,) = _one(cur, f"SELECT count(*) FROM (SELECT source FROM {pairs} p GROUP BY 1 HAVING count(*) > 1) d")
                if dup:
                    problems.append(f"도착이 둘 이상인 출발 {dup}개")
            if r.cardinality in ("1:1", "1:N"):
                (dup,) = _one(cur, f"SELECT count(*) FROM (SELECT target FROM {pairs} p GROUP BY 1 HAVING count(*) > 1) d")
                if dup:
                    problems.append(f"출발이 둘 이상인 도착 {dup}개")
            (dangling,) = _one(cur, f"SELECT count(*) FROM {pairs} p WHERE p.target NOT IN (SELECT {tkey} FROM {SCHEMA}.{tv})")
            if dangling:
                problems.append(f"도착 개념({r.target})에 없는 값 {dangling}개")
            total, linked = _one(cur, f"SELECT count(*), count(*) FILTER (WHERE {skey} IN (SELECT source FROM {pairs} p)) "
                                      f"FROM {SCHEMA}.{sv}")
            if rm.required and linked < total:
                missing = [x for (x,) in _all(cur, f"SELECT {skey} FROM {SCHEMA}.{sv} WHERE {skey} NOT IN "
                                                   f"(SELECT source FROM {pairs} p) ORDER BY 1 LIMIT {SAMPLE}")]
                problems.append(f"필수 관계인데 도착이 없는 {r.source} {total - linked}개 ({', '.join(missing)} ...)")
            errors += bool(problems)
            cover = f"{r.source} {linked}/{total} 연결" + (" (필수)" if rm.required else "")
            lines.append(f"  {'오류' if problems else 'OK':<4} {rid}: {cover}" + (f" / {', '.join(problems)}" if problems else ""))
            for ev in rm.evidence:
                lines += ["       " + x for x in compare(cur, onto, rid, ev.name, ev.sql)]

        unmapped = [c for c in onto.concepts if c not in onto.concept_maps]
        lines.append(f"[매핑 없음] 개념 {len(unmapped)}개: {', '.join(unmapped)}")
    return lines, errors


def compare(cur, onto: Ontology, rid: str, name: str, sql: str) -> list[str]:
    """같은 사실을 담은 다른 출처와 공식 매핑을 대조한다 (엔티티 해석의 근거)."""
    rows = _all(cur, f"""SELECT coalesce(m.source, e.source), m.target, e.target
                         FROM ({pairs_sql(onto, rid)}) m FULL JOIN ({sql}) e ON e.source = m.source""")
    agree = [r for r in rows if r[1] and r[1] == r[2]]
    differ = [r for r in rows if r[1] and r[2] and r[1] != r[2]]
    empty = [r for r in rows if r[1] and not r[2]]
    only = [r for r in rows if r[2] and not r[1]]
    out = [f"대조 '{name}': 일치 {len(agree)}, 다름 {len(differ)}, 비어 있음 {len(empty)}, 공식 매핑에 없음 {len(only)}"]
    for label, group, fmt in (("다름", differ, "{0}: {2} (공식 {1})"), ("비어 있음", empty, "{0} (공식 {1})"),
                              ("공식 매핑에 없음", only, "{0}: {2}")):
        if group:
            out.append(f"  {label}: " + ", ".join(fmt.format(*r) for r in sorted(group)[:8])
                       + (" ..." if len(group) > 8 else ""))
    return out


# ---------- 식별자 해석 ----------

def resolve(onto: Ontology, term: str) -> str:
    """식별자·코드·이름 하나가 무엇을 가리키는지, 공식 정의대로 이어지는 식별자가 무엇인지 돌려준다."""
    from common.database.db import connect
    term = term.strip()
    if not term:
        return "식별자를 주세요 (예: E-305, EQ-000412, PT, L-03)."
    out, official_code = [], None
    for cm in onto.code_maps.values():
        for a, b in cm.pairs.items():
            if term.upper() in (a.upper(), b.upper()):
                out.append(f"## 코드 대응: {cm.name} {cm.from_system} {a} = {cm.to_system} {b} (근거: {cm.source})")
                official_code = b

    with connect() as conn, conn.cursor() as cur:
        roots = [c for c in onto.concept_maps if onto.concept_maps[c].table]
        probes = list(filter(None, dict.fromkeys([term, official_code])))
        # 식별자가 정확히 맞는 개체를 먼저 찾고, 하나도 없을 때만 이름 일부로 찾는다
        for how, cond in (("식별자", "upper({key}::text) = upper(%s)"), ("이름 일부", "{label} ILIKE '%%' || %s || '%%'")):
            for probe in probes:
                for cid in roots:
                    m = onto.concept_maps[cid]
                    if how == "이름 일부" and not (m.label and len(probe) >= 2):
                        continue
                    cur.execute(f"SELECT * FROM {SCHEMA}.{view_name(cid)} WHERE "
                                + cond.format(key=m.key, label=m.label) + f" LIMIT {SAMPLE}", (probe,))
                    cols = [d.name for d in cur.description]
                    for row in cur.fetchall():
                        out.append(_entity(cur, onto, cid, dict(zip(cols, row)), how))
            if len(out) > (1 if official_code else 0):
                break
    if not out:
        return f"'{term}'에 해당하는 개체가 없습니다. 매핑된 개념: {', '.join(onto.concept_maps)}"
    return "\n\n".join(out)


def _entity(cur, onto: Ontology, cid: str, row: dict, how: str) -> str:
    c, key = onto.concepts[cid], onto.base_table(cid).key
    kv = row[key]
    lines = [f"## {c.name}({cid}) {kv} — {how} 일치, 뷰 {SCHEMA}.{view_name(cid)}",
             "  " + ", ".join(f"{k}={v}" for k, v in row.items() if v is not None and k != key)]
    subs = [s for s in onto.concept_maps if onto.concepts[s].parent == cid and not onto.concept_maps[s].table]
    for s in subs:
        if _one(cur, f"SELECT 1 FROM {SCHEMA}.{view_name(s)} WHERE {key} = %s", (kv,)):
            lines.append(f"  하위 개념: {onto.concepts[s].name}({s})")
    for rid, rm in onto.relationship_maps.items():
        r = onto.relationships[rid]
        pairs = pairs_sql(onto, rid)
        if r.source == cid or r.source in subs:
            if not rm.column:
                vals = [x for (x,) in _all(cur, f"SELECT target FROM ({pairs}) p WHERE source = %s AND target IS NOT NULL", (kv,))]
                if vals:
                    lines.append(f"  {r.name} ({rid}): {', '.join(map(str, vals))}")
            for ev in rm.evidence:
                got = _one(cur, f"SELECT target FROM ({ev.sql}) e WHERE source = %s", (kv,))
                official = row.get(rm.column) if rm.column else None
                if got is not None and got[0] != official:
                    lines.append(f"  주의: {ev.name} 값은 {got[0] or '(비어 있음)'}이지만 공식 해석({rid})은 {official}입니다.")
        if r.target == cid:
            vals = _all(cur, f"SELECT source FROM ({pairs}) p WHERE target = %s", (kv,))
            if vals:
                shown = ", ".join(str(x) for (x,) in vals[:10]) + (f" 외 {len(vals) - 10}개" if len(vals) > 10 else "")
                lines.append(f"  {r.inverse or r.name} ({rid}, {r.source}): {shown}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sql", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--resolve")
    args = ap.parse_args()
    onto = load(level=3)
    if args.sql:
        print(";\n\n".join(ddl(onto)) + ";")
    elif args.apply:
        print(f"{SCHEMA} 스키마에 뷰 {apply(onto)}개를 만들었습니다 ({onto.manifest.name} v{onto.manifest.version})")
    elif args.check:
        lines, errors = check(onto)
        print("\n".join(lines))
        print(f"\n오류 {errors}건")
        return 1 if errors else 0
    else:
        print(resolve(onto, args.resolve))
    return 0


if __name__ == "__main__":
    sys.exit(main())
