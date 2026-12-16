"""정의를 사람·에이전트가 읽는 글로 바꾼다. 에이전트 도구(lookup_ontology)가 이 함수를 그대로 쓴다.

    from ontology_core.loader import load
    from ontology_core.lookup import lookup
    print(lookup(load(level=2), "정비 이력"))

매핑까지 읽은 정의(level 3)면 개념과 관계마다 데이터 위치(sem 뷰·열)와 식별자 규칙을 함께 적는다.
"""
from __future__ import annotations

from ontology_core.model import Concept, Ontology, normalize

MAX_HITS = 4


def find(onto: Ontology, term: str) -> list[Concept]:
    """이름·동의어·ID가 일치하는 개념을 먼저, 부분 일치를 다음, 정의에 나오는 개념을 마지막에 돌려준다."""
    key = normalize(term)
    exact, partial, mention = [], [], []
    for c in onto.concepts.values():
        labels = [normalize(x) for x in (c.id, c.name, *c.synonyms)]
        if key in labels:
            exact.append(c)
        elif any(len(x) >= 2 and (x in key or key in x) for x in labels):
            partial.append(c)
        elif key in normalize(c.definition):
            mention.append(c)
    return (exact + partial + mention)[:MAX_HITS]


def _label(onto: Ontology, cid: str) -> str:
    return f"{onto.concepts[cid].name}({cid})"


def render(onto: Ontology, c: Concept) -> str:
    lines = [f"## {c.name} ({c.id})", f"정의: {c.definition}"]
    if c.parent:
        lines.append(f"상위 개념: {_label(onto, c.parent)}")
    children = [_label(onto, x.id) for x in onto.concepts.values() if x.parent == c.id]
    if children:
        lines.append(f"하위 개념: {', '.join(children)}")
    if c.synonyms:
        lines.append(f"동의어: {', '.join(c.synonyms)}")
    for d in c.not_to_confuse:
        lines.append(f"헷갈리기 쉬운 개념 {_label(onto, d.concept)}: {d.difference}")
    rels = [r for r in onto.relationships.values() if c.id in (r.source, r.target)]
    if onto.concept_maps:
        lines.append(_where_concept(onto, c.id))
    if rels:
        lines.append("관계:")
        for r in rels:
            lines.append(f"- {_label(onto, r.source)} → {_label(onto, r.target)} [{r.cardinality}] "
                         f"{r.name}: {r.definition}")
            if r.id in onto.relationship_maps:
                lines.append(f"  데이터: {_where_relationship(onto, r.id)}")
    lines.append(f"근거: {c.source}")
    return "\n".join(lines)


def _where_concept(onto: Ontology, cid: str) -> str:
    from ontology_core.semantic import SCHEMA, view_name
    m = onto.concept_maps.get(cid)
    if not m:
        return "데이터: 매핑 없음"
    key = onto.base_table(cid).key
    origin = m.table if m.table else f"{SCHEMA}.{view_name(onto.concepts[cid].parent)}"
    cond = f", 조건 {m.filter}" if m.filter else ""
    return f"데이터: {SCHEMA}.{view_name(cid)} (키 {key}, 원천 {origin}{cond})"


def _where_relationship(onto: Ontology, rid: str) -> str:
    from ontology_core.semantic import SCHEMA, keys, view_name
    m, r = onto.relationship_maps[rid], onto.relationships[rid]
    where = (f"{SCHEMA}.{view_name(r.source)}.{m.column}" if m.column
             else f"{SCHEMA}.{rid}({', '.join(keys(onto, rid))})")
    return f"{where} — {m.rule}"


def index(onto: Ontology) -> str:
    names = ", ".join(f"{c.name}({c.id})" for c in onto.concepts.values())
    return f"정의된 개념 {len(onto.concepts)}개: {names}"


def lookup(onto: Ontology, term: str) -> str:
    term = term.strip()
    hits = find(onto, term) if term else []
    if not hits:
        head = f"'{term}'에 해당하는 개념이 없습니다.\n" if term else ""
        return head + index(onto)
    return "\n\n".join(render(onto, c) for c in hits)
