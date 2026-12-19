"""원천 변화 감지 (40장). 원천 DB가 정의 몰래 바뀐 것을 찾는다.

    python -m ontology_core.drift --snapshot     # 지금 원천의 카탈로그·코드 값을 source_snapshot.json에 저장 (릴리스 때 갱신)
    python -m ontology_core.drift                # 지금 원천을 스냅숏·정의와 비교. 끊김이 있으면 종료 코드 1
    python -m ontology_core.drift --json out.json

semantic --check(30장, 39장 원천 열)는 정의가 가리키는 곳만 본다. 정의가 모르는 변화(새 열, 새 상태 값, 새 코드)는
정의 쪽에서는 보이지 않는다. 그래서 정의를 내보낼 때 원천의 모습을 스냅숏으로 남기고, 그 뒤의 차이를 센다.

    끊김   정의가 가리키는 열·테이블이 없음, 흐름에 없는 상태 값, 코드 대응표에 없는 코드
           (지금 결과가 틀리거나 다음 semantic --apply가 실패한다)
    주의   매핑한 열의 형식이 바뀜, 매핑한 테이블의 분류 열에 새 값 (행 조건·규칙 조건이 놓칠 수 있다)
    후보   매핑한 테이블의 새 열, 같은 스키마의 새 테이블 (정의에 넣을지 사람이 정한다)

분류 열: 글자 열 중 서로 다른 값이 12개 이하이고 값이 짧은(20자 이하) 열. 키·이름·다른 개념을 가리키는 열과
*_id, *_no, *_name, *_by 열은 뺀다. 값 목록을 스냅숏에 남긴다.
코드 열: 스냅숏의 값이 모두 어떤 코드 대응표의 원래 코드인 분류 열. 새 값은 그 대응표에 없는 코드다.
LLM은 쓰지 않는다. 고칠 정의를 제안하는 일은 이 결과를 받아 따로 한다(experiments/ontology_operations/drift_drill.py).
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from ontology_core.loader import CORE, load, map_key, workflow_key
from ontology_core.model import Ontology

SNAPSHOT = CORE / "source_snapshot.json"
MAX_DOMAIN = 12
MAX_CODE = 20
SEVERITY = {"끊김": 3, "주의": 2, "후보": 1}


@dataclass
class Drift:
    severity: str
    kind: str
    where: str
    detail: str
    owner: str
    definition: str   # 고칠 곳 (정의 키)


def source_schemas(onto: Ontology) -> list[str]:
    return sorted({m.table.split(".")[0] for m in onto.concept_maps.values() if m.table})


def catalog(onto: Ontology) -> dict:
    """원천 스키마의 테이블·열·형식과 분류 열의 값."""
    from common.database.db import connect
    schemas = source_schemas(onto)
    keys = {m.table: {m.key, m.label} for m in onto.concept_maps.values() if m.table}
    for rid, rm in onto.relationship_maps.items():   # 다른 개념을 가리키는 열은 분류 열이 아니다 (끊긴 참조는 semantic --check가 본다)
        src = onto.concept_maps.get(onto.relationships[rid].source)
        if rm.fk and src and src.table:
            keys.setdefault(src.table, set()).add(rm.fk)
    tables: dict[str, dict[str, str]] = {}
    domains: dict[str, list[str]] = {}
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT table_schema, table_name, column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema = ANY(%s) ORDER BY 1, 2, ordinal_position", (schemas,))
        for s, t, c, typ in cur.fetchall():
            tables.setdefault(f"{s}.{t}", {})[c] = typ
        for tname, cols in tables.items():
            for c, typ in cols.items():
                if typ != "text" or c in keys.get(tname, set()) or c.endswith(("_id", "_no", "_name", "_by")):
                    continue
                cur.execute(f'SELECT DISTINCT "{c}" FROM {tname} WHERE "{c}" IS NOT NULL LIMIT {MAX_DOMAIN + 1}')
                vals = sorted(str(v) for (v,) in cur.fetchall())
                if 0 < len(vals) <= MAX_DOMAIN and max(map(len, vals)) <= MAX_CODE:  # 긴 글(비고, 사유)은 뺀다
                    domains[f"{tname}.{c}"] = vals
    return {"schemas": schemas, "tables": tables, "domains": domains}


def compare(onto: Ontology, snap: dict, now: dict) -> list[Drift]:
    out: list[Drift] = []
    owners = onto.owners

    # 1. 정의가 가리키는 열·테이블 (끊김)
    for cid, m in onto.concept_maps.items():
        if not m.table:
            continue
        have = now["tables"].get(m.table)
        mk = map_key(cid)
        if have is None:
            out.append(Drift("끊김", "테이블 없음", m.table, f"{cid} 매핑의 원천 테이블이 없습니다", owners.get(mk, "?"), mk))
            continue
        need = [m.key, *([m.label] if m.label else []), *(m.source_column(c) for c in m.columns)]
        need += [rm.fk for rid, rm in onto.relationship_maps.items()
                 if rm.fk and onto.relationships[rid].source == cid]
        for c in dict.fromkeys(need):
            if c not in have:
                gone_type = snap["tables"].get(m.table, {}).get(c)
                new_cols = sorted(set(have) - set(snap["tables"].get(m.table, {})))
                hint = f" 스냅숏에 없던 열: {', '.join(new_cols)}" if new_cols else ""
                out.append(Drift("끊김", "원천 열 없음", f"{m.table}.{c}",
                                 f"{cid} 매핑이 쓰는 열이 없습니다 (스냅숏 형식 {gone_type or '?'}).{hint}",
                                 owners.get(mk, "?"), mk))

    # 2. 형식 변경, 새 열, 새 테이블
    # 한 테이블을 여러 개념이 쓸 수 있다(정비 작업과 정비 승인). 열을 가장 많이 내보내는 매핑을 고칠 곳으로 본다
    mapped: dict[str, str] = {}
    used_by: dict[str, set[str]] = {}
    for cid, m in sorted(onto.concept_maps.items(), key=lambda x: -len(x[1].columns)):
        if m.table:
            mapped.setdefault(m.table, cid)
            used_by.setdefault(m.table, set()).update({m.key, m.label, *(m.source_column(c) for c in m.columns)})
    for tname, cols in now["tables"].items():
        old = snap["tables"].get(tname)
        if old is None:
            out.append(Drift("후보", "새 테이블", tname, f"열 {len(cols)}개: {', '.join(list(cols)[:8])}",
                             "?", ""))
            continue
        cid = mapped.get(tname)
        m = onto.concept_maps.get(cid) if cid else None
        used = used_by.get(tname, set())
        for c, typ in cols.items():
            if c not in old:
                if m:
                    out.append(Drift("후보", "새 열", f"{tname}.{c}", f"형식 {typ}. {cid} 매핑에 넣을지 정합니다",
                                     owners.get(map_key(cid), "?"), map_key(cid)))
            elif old[c] != typ and c in used:
                out.append(Drift("주의", "형식 바뀜", f"{tname}.{c}", f"{old[c]} → {typ}",
                                 owners.get(map_key(cid), "?"), map_key(cid)))

    # 3. 분류 열의 새 값: 흐름 상태(끊김), 코드 대응표(끊김), 그 밖(주의)
    states = {}
    for wid, w in onto.workflows.items():
        m = onto.base_table(w.concept)
        if m:
            states[f"{m.table}.{m.source_column(w.state)}"] = (wid, {s.id for s in w.states})
    for col, vals in now["domains"].items():
        before = set(snap["domains"].get(col, []))
        tname = col.rsplit(".", 1)[0]
        if col in states:
            wid, allowed = states[col]
            if extra := sorted(set(vals) - allowed):
                out.append(Drift("끊김", "흐름에 없는 상태", col, f"{wid}의 상태에 없는 값: {', '.join(extra)}",
                                 owners.get(workflow_key(wid), "?"), workflow_key(wid)))
            continue
        new_vals = sorted(set(vals) - before)
        if not new_vals or not before:
            continue
        code = next((cm for cm in onto.code_maps.values() if before <= set(cm.pairs)), None)
        if code:  # 대응표에 이미 넣었으면 해소된 것이다
            if missing := sorted(set(vals) - set(code.pairs)):
                out.append(Drift("끊김", "대응표에 없는 코드", col,
                                 f"코드 대응표 {code.id}({code.from_system} → {code.to_system})에 없는 값: {', '.join(missing)}",
                                 owners.get(map_key(code.id), "?"), map_key(code.id)))
        elif tname in mapped:
            cid = mapped[tname]
            out.append(Drift("주의", "새 분류 값", col, f"새 값: {', '.join(new_vals)} (행 조건·규칙 조건 확인)",
                             owners.get(map_key(cid), "?"), map_key(cid)))
    return sorted(out, key=lambda d: (-SEVERITY[d.severity], d.kind, d.where))


def render(drifts: list[Drift]) -> str:
    if not drifts:
        return "원천 변화 없음"
    lines = []
    for sev in ("끊김", "주의", "후보"):
        group = [d for d in drifts if d.severity == sev]
        if group:
            lines.append(f"[{sev}] {len(group)}건")
            lines += [f"  {d.kind}: {d.where} — {d.detail}" + (f" (고칠 곳 {d.definition}, {d.owner})" if d.definition else "")
                      for d in group]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", action="store_true", help="지금 원천을 스냅숏으로 저장")
    ap.add_argument("--json", help="결과 JSON")
    args = ap.parse_args()
    onto = load(level=5)
    now = catalog(onto)
    if args.snapshot:
        SNAPSHOT.write_text(json.dumps(now, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"저장: {SNAPSHOT.relative_to(CORE.parent)} (테이블 {len(now['tables'])}개, 분류 열 {len(now['domains'])}개)")
        return 0
    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    drifts = compare(onto, snap, now)
    print(render(drifts))
    if args.json:
        Path(args.json).write_text(json.dumps([asdict(d) for d in drifts], ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if any(d.severity == "끊김" for d in drifts) else 0


if __name__ == "__main__":
    sys.exit(main())
