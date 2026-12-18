"""객체 API (34장). 정의(개념·매핑·관계)와 sem 뷰로 객체 유형, 속성, 링크를 만들고 정해진 조회만 허용한다.

    python -m ontology_core.objects --types                       # 객체 유형 목록
    python -m ontology_core.objects --describe Equipment          # 속성과 링크
    python -m ontology_core.objects --get Equipment E-101         # 기본 키로 객체 하나
    python -m ontology_core.objects --links Component SM-200 asset_has_component_inverse
    python -m ontology_core.objects --check                       # 모든 링크를 양쪽에서 따라가 개수를 대조한다. 어긋나면 종료 코드 1

조회 네 가지
    get        기본 키로 객체 하나. 하나로 이어지는 링크는 대상의 키와 이름을, 여럿으로 이어지는 링크는 개수를 붙인다
    search     속성 조건으로 찾기 (정렬, 최대 50개)
    aggregate  속성으로 묶어 개수·합계·평균·최솟값·최댓값. 묶는 기준에 링크 경로(링크.링크.속성)를 쓸 수 있다 (35장)
    linked     링크를 따라 이어진 객체 (조건, 정렬, 최대 50개)

자유 SQL은 받지 않는다. 유형·속성·링크 이름은 정의에 있는 것만 쓸 수 있고, 값은 모두 바인딩 인자로 넘긴다.
링크는 관계 하나에 두 방향이 있다. 정방향은 관계 ID, 역방향은 관계 ID에 _inverse를 붙인 이름이다.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from functools import lru_cache

from psycopg import sql

from ontology_core.model import Ontology, normalize
from ontology_core.semantic import SCHEMA, keys, view_name

MAX_ROWS = 50
OPS = {"=": "=", "eq": "=", "!=": "<>", "<>": "<>", "ne": "<>", "<": "<", "lt": "<", "<=": "<=", "le": "<=",
       ">": ">", "gt": ">", ">=": ">=", "ge": ">=", "in": "in", "like": "like", "is_null": "is_null",
       "not_null": "not_null"}
AGGS = {"count", "count_distinct", "sum", "avg", "min", "max"}


class ObjectError(ValueError):
    pass


@dataclass(frozen=True)
class Link:
    api_name: str           # 관계 ID 또는 관계 ID + _inverse
    relationship: str
    forward: bool           # 관계의 출발 쪽에서 읽으면 True
    target: str             # 이어지는 객체 유형 (개념 ID)
    many: bool              # 이어지는 객체가 여럿일 수 있는가
    column: str | None      # 하나로 이어지는 정방향 링크가 값을 담은 속성
    name: str               # 사람이 읽는 이름
    rule: str
    required: bool


@dataclass
class ObjectType:
    id: str
    api_name: str
    name: str
    definition: str
    parent: str | None
    key: str
    title: str | None
    filter: str | None
    properties: dict[str, tuple[str, str]] = field(default_factory=dict)  # 이름 → (자료형, 설명)
    links: dict[str, Link] = field(default_factory=dict)


def _cards(cardinality: str, forward: bool) -> bool:
    """링크 방향에서 본 '여럿' 여부."""
    src, tgt = cardinality.split(":")
    return (tgt if forward else src) in ("N", "M")


@lru_cache(maxsize=1)
def _columns() -> dict[str, dict[str, tuple[str, str]]]:
    """sem 뷰 → 열 → (자료형, 열 주석). 뷰는 semantic.apply가 만든다."""
    from common.database.db import connect
    out: dict[str, dict[str, tuple[str, str]]] = {}
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod),
                              coalesce(col_description(c.oid, a.attnum), '')
                       FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                       WHERE n.nspname = %s AND c.relkind = 'v' ORDER BY c.relname, a.attnum""", (SCHEMA,))
        for view, col, typ, note in cur.fetchall():
            out.setdefault(view, {})[col] = (typ, note)
    return out


def object_types(onto: Ontology) -> dict[str, ObjectType]:
    """매핑이 있는 개념마다 객체 유형 하나. 하위 개념은 상위 개념의 키와 속성을 물려받는다."""
    cols = _columns()
    out = {}
    for cid, m in onto.concept_maps.items():
        c, base = onto.concepts[cid], onto.base_table(cid)
        props = cols.get(view_name(cid))
        if props is None:
            raise ObjectError(f"sem.{view_name(cid)} 뷰가 없습니다. python -m ontology_core.semantic --apply 를 먼저 실행하세요")
        title = m.label or next((onto.concept_maps[p].label for p in _ancestors(onto, cid)
                                 if p in onto.concept_maps and onto.concept_maps[p].label), None)
        out[cid] = ObjectType(cid, view_name(cid), c.name, c.definition, c.parent, base.key, title, m.filter, dict(props))
    for rid, rm in onto.relationship_maps.items():
        r = onto.relationships[rid]
        for cid, t in out.items():
            if onto.is_a(cid, r.source):
                t.links[rid] = Link(rid, rid, True, r.target, _cards(r.cardinality, True), rm.column,
                                    r.name, rm.rule, rm.required)
            if onto.is_a(cid, r.target):
                name = f"{rid}_inverse"
                t.links[name] = Link(name, rid, False, r.source, _cards(r.cardinality, False), None,
                                     r.inverse or f"{r.name} (역방향)", rm.rule, False)
    return out


def _ancestors(onto: Ontology, cid: str) -> list[str]:
    out, cur = [], onto.concepts[cid].parent
    while cur:
        out.append(cur)
        cur = onto.concepts[cur].parent
    return out


def find_type(types: dict[str, ObjectType], onto: Ontology, name: str) -> ObjectType:
    """개념 ID, API 이름(sem 뷰 이름), 한국어 이름, 동의어 어느 것으로도 찾는다."""
    key = normalize(name.removeprefix(f"{SCHEMA}."))
    for t in types.values():
        labels = {normalize(t.id), normalize(t.api_name), normalize(t.name),
                  *(normalize(s) for s in onto.concepts[t.id].synonyms)}
        if key in labels:
            return t
    raise ObjectError(f"객체 유형 '{name}'이(가) 없습니다. 있는 유형: {', '.join(x.api_name for x in types.values())}")


# ---------- 조회 ----------

def _view(t: ObjectType) -> sql.Composable:
    return sql.Identifier(SCHEMA, t.api_name)


def _prop(t: ObjectType, name: str) -> str:
    if name not in t.properties:
        raise ObjectError(f"{t.api_name}에 속성 '{name}'이(가) 없습니다. 있는 속성: {', '.join(t.properties)}")
    return name


def _scalar(v):
    return v if v is None or isinstance(v, (bool, list)) else str(v)


def conditions(t: ObjectType, where: list[dict] | None, alias: str = "o") -> tuple[list[sql.Composable], list]:
    """[{property, op, value}] → (조건 목록, 인자). 모든 조건을 AND로 묶는다."""
    parts, args = [], []
    for cond in where or []:
        p = _prop(t, cond.get("property", ""))
        op = OPS.get(str(cond.get("op", "=")).lower())
        if not op:
            raise ObjectError(f"연산자 '{cond.get('op')}'은(는) 쓸 수 없습니다. 쓸 수 있는 것: {', '.join(sorted(set(OPS)))}")
        col = sql.SQL("{}.{}").format(sql.Identifier(alias), sql.Identifier(p))
        v = cond.get("value")
        if op == "is_null":
            parts.append(sql.SQL("{} IS NULL").format(col))
        elif op == "not_null":
            parts.append(sql.SQL("{} IS NOT NULL").format(col))
        elif op == "in":
            vals = v if isinstance(v, list) else [x.strip() for x in str(v).split(",")]
            parts.append(sql.SQL("{}::text = ANY(%s)").format(col))
            args.append([str(x) for x in vals])
        elif op == "like":
            parts.append(sql.SQL("{}::text ILIKE %s").format(col))
            args.append(str(v))
        else:
            parts.append(sql.SQL("{} {} %s").format(col, sql.SQL(op)))
            args.append(_scalar(v))
    return parts, args


def _where(parts: list[sql.Composable]) -> sql.Composable:
    return sql.SQL(" WHERE ") + sql.SQL(" AND ").join(parts) if parts else sql.SQL("")


def _order(t: ObjectType, order_by: str | None, alias: str = "o") -> sql.Composable:
    if not order_by:
        return sql.SQL(" ORDER BY {}.{}").format(sql.Identifier(alias), sql.Identifier(t.key))
    desc = order_by.startswith("-")
    p = _prop(t, order_by.lstrip("-"))
    return sql.SQL(" ORDER BY {}.{} {} NULLS LAST").format(sql.Identifier(alias), sql.Identifier(p),
                                                          sql.SQL("DESC" if desc else "ASC"))


def _run(query: sql.Composable, args: list) -> tuple[list[str], list[tuple]]:
    from common.database.db import connect
    with connect() as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = '15s'")
            cur.execute(query, args)
            return [d.name for d in cur.description], cur.fetchall()


@dataclass
class Result:
    type: ObjectType
    columns: list[str]
    rows: list[tuple]
    total: int
    note: str = ""


def search(onto: Ontology, type_name: str, where: list[dict] | None = None, order_by: str | None = None,
           limit: int = MAX_ROWS, properties: list[str] | None = None) -> Result:
    types = object_types(onto)
    t = find_type(types, onto, type_name)
    parts, args = conditions(t, where)
    cols = [t.key] + [_prop(t, p) for p in (properties or []) if p != t.key] if properties else list(t.properties)
    sel = sql.SQL(", ").join(sql.SQL("o.{}").format(sql.Identifier(c)) for c in cols)
    limit = max(1, min(int(limit or MAX_ROWS), MAX_ROWS))
    q = sql.SQL("SELECT {}, count(*) OVER () FROM {} o").format(sel, _view(t)) + _where(parts) + _order(t, order_by) \
        + sql.SQL(" LIMIT {}").format(sql.Literal(limit))
    names, rows = _run(q, args)
    total = rows[0][-1] if rows else 0
    return Result(t, names[:-1], [r[:-1] for r in rows], total)


def get(onto: Ontology, type_name: str, key: str) -> tuple[ObjectType, dict | None, dict[str, str]]:
    """(유형, 속성, 링크 이름 → 요약). 없으면 속성이 None."""
    types = object_types(onto)
    t = find_type(types, onto, type_name)
    res = search(onto, t.id, [{"property": t.key, "op": "=", "value": key}], limit=1)
    if not res.rows:
        return t, None, {}
    obj = dict(zip(res.columns, res.rows[0]))
    summary = {}
    for name, link in t.links.items():
        if link.many:
            summary[name] = f"{linked(onto, t.id, key, name, limit=1).total}개"
            continue
        r = linked(onto, t.id, key, name, limit=1)
        if not r.rows:
            summary[name] = "없음"
            continue
        tt = types[link.target]
        row = dict(zip(r.columns, r.rows[0]))
        label = f" ({row[tt.title]})" if tt.title and row.get(tt.title) else ""
        summary[name] = f"{row[tt.key]}{label}"
    return t, obj, summary


def linked(onto: Ontology, type_name: str, key: str, link_name: str, where: list[dict] | None = None,
           order_by: str | None = None, limit: int = MAX_ROWS) -> Result:
    """링크를 따라 이어진 객체. 이어진 쪽 유형의 속성으로 거르고 정렬한다."""
    types = object_types(onto)
    t = find_type(types, onto, type_name)
    if link_name not in t.links:
        raise ObjectError(f"{t.api_name}에 링크 '{link_name}'이(가) 없습니다. 있는 링크: {', '.join(t.links)}")
    link = t.links[link_name]
    tt = types[link.target]
    rm = onto.relationship_maps[link.relationship]
    parts, args = conditions(tt, where)
    if rm.column and link.forward:    # 이 객체의 속성 값 = 대상의 키
        src = sql.SQL("{} o JOIN {} s ON s.{} = o.{} AND s.{} = %s").format(
            _view(tt), _view(t), sql.Identifier(rm.column), sql.Identifier(tt.key), sql.Identifier(t.key))
    elif rm.column:                   # 대상의 속성 값 = 이 객체의 키
        src = sql.SQL("{} o").format(_view(tt))
        parts.insert(0, sql.SQL("o.{} = %s").format(sql.Identifier(rm.column)))
    else:                             # 짝 목록 뷰 sem.<관계 ID>
        s, tk = keys(onto, link.relationship)
        mine, theirs = (s, tk) if link.forward else (tk, s)
        src = sql.SQL("{} o JOIN {} p ON p.{} = o.{} AND p.{} = %s").format(
            _view(tt), sql.Identifier(SCHEMA, link.relationship), sql.Identifier(theirs), sql.Identifier(tt.key),
            sql.Identifier(mine))
    sel = sql.SQL(", ").join(sql.SQL("o.{}").format(sql.Identifier(c)) for c in tt.properties)
    limit = max(1, min(int(limit or MAX_ROWS), MAX_ROWS))
    q = sql.SQL("SELECT DISTINCT {}, count(*) OVER () FROM ").format(sel) + src + _where(parts) \
        + _order(tt, order_by) + sql.SQL(" LIMIT {}").format(sql.Literal(limit))
    names, rows = _run(q, [key, *args])
    return Result(tt, names[:-1], [x[:-1] for x in rows], rows[0][-1] if rows else 0)


def _path(types: dict[str, ObjectType], t: ObjectType, path: str, n: int) -> tuple[list[sql.Composable], sql.Composable]:
    """'equipment_on_line.line_in_factory' 같은 경로 → (조인 목록, 묶을 열).
    경로는 하나로 이어지는 정방향 링크(값을 속성에 담은 링크)만 쓴다. 31장 지표의 차원 경로와 같은 규칙이다.
    마지막 이름이 링크면 대상의 키로, 속성이면 그 속성으로 묶는다."""
    parts = path.split(".")
    joins, cur, alias = [], t, "o"
    for i, name in enumerate(parts):
        last = i == len(parts) - 1
        if last and name in cur.properties:
            return joins, sql.SQL("{}.{}").format(sql.Identifier(alias), sql.Identifier(name))
        link = cur.links.get(name)
        if not link or not link.forward or not link.column:
            raise ObjectError(f"경로 '{path}'의 '{name}'은(는) {cur.api_name}의 속성이나 하나로 이어지는 정방향 링크가 아닙니다")
        if last:
            return joins, sql.SQL("{}.{}").format(sql.Identifier(alias), sql.Identifier(link.column))
        nxt = types[link.target]
        new = f"p{n}_{i}"
        joins.append(sql.SQL(" LEFT JOIN {} {} ON {}.{} = {}.{}").format(
            _view(nxt), sql.Identifier(new), sql.Identifier(new), sql.Identifier(nxt.key),
            sql.Identifier(alias), sql.Identifier(link.column)))
        cur, alias = nxt, new
    raise ObjectError(f"경로 '{path}'가 비었습니다")


def aggregate(onto: Ontology, type_name: str, metrics: list[str], group_by: list[str] | None = None,
              where: list[dict] | None = None, limit: int = MAX_ROWS) -> Result:
    """metrics: count, count_distinct:속성, sum:속성, avg:속성, min:속성, max:속성. 첫 값이 큰 순서로 정렬한다.
    group_by: 속성 이름, 또는 링크 경로 (예: lot_produced_by.equipment_on_line.line_in_factory)."""
    types = object_types(onto)
    t = find_type(types, onto, type_name)
    joins, gcols, names = [], [], []
    for i, g in enumerate((group_by or [])[:3]):
        if "." in g:
            j, col = _path(types, t, g, i)
            joins += j
        else:
            col = sql.SQL("o.{}").format(sql.Identifier(_prop(t, g)))
        gcols.append(col + sql.SQL(" AS {}").format(sql.Identifier(g)))
        names.append(col)
    exprs = []
    for m in metrics or ["count"]:
        fn, _, p = m.partition(":")
        fn = fn.strip().lower()
        if fn not in AGGS:
            raise ObjectError(f"집계 '{m}'은(는) 쓸 수 없습니다. 쓸 수 있는 것: count, count_distinct:속성, sum:속성, avg:속성, min:속성, max:속성")
        if fn == "count" and not p:
            exprs.append(sql.SQL("count(*) AS count"))
            continue
        col = sql.SQL("o.{}").format(sql.Identifier(_prop(t, p.strip())))
        body = sql.SQL("count(DISTINCT {})").format(col) if fn == "count_distinct" else \
            sql.SQL("{}({})").format(sql.SQL(fn), col)
        exprs.append(body + sql.SQL(" AS {}").format(sql.Identifier(f"{fn}_{p.strip()}")))
    parts, args = conditions(t, where)
    q = sql.SQL("SELECT {} FROM {} o").format(sql.SQL(", ").join(gcols + exprs), _view(t)) + sql.Composed(joins) \
        + _where(parts)
    if gcols:
        q += sql.SQL(" GROUP BY {} ORDER BY {} DESC NULLS LAST").format(
            sql.SQL(", ").join(names), sql.SQL(str(len(gcols) + 1)))
    limit = max(1, min(int(limit or MAX_ROWS), MAX_ROWS))
    q += sql.SQL(" LIMIT {}").format(sql.Literal(limit))
    cols, rows = _run(q, args)
    return Result(t, cols, rows, len(rows))


# ---------- 에이전트·사람이 읽는 글 ----------

def render_types(onto: Ontology) -> str:
    lines = ["객체 유형 (API 이름: 이름, 기본 키, 표시 이름)"]
    for t in object_types(onto).values():
        parent = f", 상위 {view_name(t.parent)}" if t.parent else ""
        lines.append(f"- {t.api_name}: {t.name}, 키 {t.key}" + (f", 이름 {t.title}" if t.title else "") + parent)
    lines.append("속성과 링크는 describe_object_type으로 확인합니다.")
    return "\n".join(lines)


def render_type(onto: Ontology, type_name: str) -> str:
    types = object_types(onto)
    t = find_type(types, onto, type_name)
    lines = [f"## 객체 유형 {t.api_name} ({t.name}, {t.id})", f"정의: {t.definition}", f"기본 키: {t.key}"]
    if t.title:
        lines.append(f"표시 이름: {t.title}")
    if t.parent:
        lines.append(f"상위 유형: {view_name(t.parent)} 중 조건 {t.filter}")
    lines.append("속성:")
    for name, (typ, note) in t.properties.items():
        lines.append(f"- {name} ({typ})" + (f": {note}" if note else ""))
    lines.append("링크 (이름 → 이어지는 유형, 하나/여럿):")
    for name, link in t.links.items():
        many = "여럿" if link.many else "하나"
        via = f", 값은 속성 {link.column}" if link.column and link.forward else ""
        req = ", 반드시 있음" if link.required else ""
        lines.append(f"- {name} → {types[link.target].api_name} ({many}{via}{req}): {link.name}. {link.rule}")
    return "\n".join(lines)


def render_rows(res: Result) -> str:
    if not res.rows:
        return f"{res.type.api_name}: 조건에 맞는 객체가 없습니다."
    head = f"{res.type.api_name} {res.total}개" + (f" 중 {len(res.rows)}개 표시" if res.total > len(res.rows) else "")
    lines = [head, "\t".join(res.columns)] + ["\t".join("" if v is None else str(v) for v in r) for r in res.rows]
    return "\n".join(lines)


def render_aggregate(res: Result) -> str:
    if not res.rows:
        return f"{res.type.api_name}: 집계할 객체가 없습니다."
    return "\n".join([f"{res.type.api_name} 집계", "\t".join(res.columns)]
                     + ["\t".join("" if v is None else str(round(v, 4) if isinstance(v, float) else v) for v in r)
                        for r in res.rows])


def render_object(onto: Ontology, type_name: str, key: str) -> str:
    t, obj, summary = get(onto, type_name, key)
    if obj is None:
        return f"{t.api_name}에 키 {key}인 객체가 없습니다. 식별자가 다른 체계라면 resolve_identifier로 먼저 확인하세요."
    lines = [f"## {t.api_name} {key}" + (f" ({obj[t.title]})" if t.title and obj.get(t.title) else "")]
    lines += [f"- {k}: {v}" for k, v in obj.items() if k != t.key]
    lines.append("링크:")
    lines += [f"- {name}: {v}" for name, v in summary.items()]
    return "\n".join(lines)


# ---------- 검사 ----------

def check(onto: Ontology) -> list[str]:
    """링크마다 양쪽 방향에서 센 짝의 수가 같은지, 필수 링크가 빠진 객체가 없는지 본다."""
    types = object_types(onto)
    errors = []
    for rid in onto.relationship_maps:
        r = onto.relationships[rid]
        rm = onto.relationship_maps[rid]
        src, tgt = types[r.source], types[r.target]
        if rm.column:
            q = sql.SQL("SELECT count(*), count(*) FILTER (WHERE o.{c} IS NULL) FROM {v} o").format(
                c=sql.Identifier(rm.column), v=_view(src))
            (_, missing), = _run(q, [])[1]
            q2 = sql.SQL("SELECT count(*) FROM {v} o JOIN {tv} t ON t.{tk} = o.{c}").format(
                v=_view(src), tv=_view(tgt), tk=sql.Identifier(tgt.key), c=sql.Identifier(rm.column))
            q3 = sql.SQL("SELECT count(*) FROM {v} o WHERE o.{c} IS NOT NULL").format(
                v=_view(src), c=sql.Identifier(rm.column))
            joined, filled = _run(q2, [])[1][0][0], _run(q3, [])[1][0][0]
            if joined != filled:
                errors.append(f"{rid}: 값이 있는 {filled}개 중 {filled - joined}개가 {tgt.api_name}에 없습니다")
            if rm.required and missing:
                errors.append(f"{rid}: 반드시 있어야 하는데 {missing}개 객체에 값이 없습니다")
        else:
            s, tk = keys(onto, rid)
            q = sql.SQL("SELECT count(*) FROM {p} p LEFT JOIN {tv} t ON t.{tkey} = p.{tk} WHERE t.{tkey} IS NULL").format(
                p=sql.Identifier(SCHEMA, rid), tv=_view(tgt), tkey=sql.Identifier(tgt.key), tk=sql.Identifier(tk))
            dangling = _run(q, [])[1][0][0]
            if dangling:
                errors.append(f"{rid}: 짝 {dangling}개의 대상이 {tgt.api_name}에 없습니다")
    return errors


def main() -> int:
    from ontology_core.loader import load
    ap = argparse.ArgumentParser(description="ontology_core 객체 API")
    ap.add_argument("--types", action="store_true")
    ap.add_argument("--describe")
    ap.add_argument("--get", nargs=2, metavar=("TYPE", "KEY"))
    ap.add_argument("--links", nargs=3, metavar=("TYPE", "KEY", "LINK"))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    onto = load(level=5)
    if args.types:
        types = object_types(onto)
        print(render_types(onto))
        props = sum(len(t.properties) for t in types.values())
        links = sum(len(t.links) for t in types.values())
        print(f"\n객체 유형 {len(types)}개, 속성 {props}개, 링크(방향별, 상속 포함) {links}개")
    if args.describe:
        print(render_type(onto, args.describe))
    if args.get:
        print(render_object(onto, *args.get))
    if args.links:
        print(render_rows(linked(onto, *args.links)))
    if args.check:
        errors = check(onto)
        print("\n".join(errors) if errors else f"링크 {len(onto.relationship_maps)}개 검사: 문제 없음")
        return 1 if errors else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
