"""정의를 사람·에이전트가 읽는 글로 바꾼다. 에이전트 도구(lookup_ontology)가 이 함수를 그대로 쓴다.

    from ontology_core.loader import load
    from ontology_core.lookup import lookup
    print(lookup(load(level=2), "정비 이력"))

매핑까지 읽은 정의(level 3)면 개념과 관계마다 데이터 위치(sem 뷰·열)와 식별자 규칙을 함께 적는다.
지표·규칙까지 읽은 정의(level 4)면 지표 산식·버전과 규칙 조건·경계값·예외도 찾아 적는다.
행동까지 읽은 정의(level 5)면 행동의 입력, 실행자가 채우는 값, 막는 규칙과 알리는 규칙도 찾아 적는다.
"""
from __future__ import annotations

from ontology_core.model import Action, Concept, Metric, Ontology, Rule, normalize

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
    if onto.concept_maps and not any(m.concept == c.id for m in onto.metrics.values()):
        lines.append(_where_concept(onto, c.id))
    if rels:
        lines.append("관계:")
        for r in rels:
            lines.append(f"- {_label(onto, r.source)} → {_label(onto, r.target)} [{r.cardinality}] "
                         f"{r.name}: {r.definition}")
            if r.id in onto.relationship_maps:
                lines.append(f"  데이터: {_where_relationship(onto, r.id)}")
    for m in onto.metrics.values():
        if m.concept == c.id:
            lines.append(f"공식 지표: {m.name}({m.id}) — 계산은 compute_metric")
    for r in onto.rules.values():
        if any(onto.is_a(c.id, chk.applies_to) or onto.is_a(chk.applies_to, c.id) for chk in r.checks):
            by_actor = all("{actor}" in (chk.require or "") + (chk.when or "") for chk in r.checks)
            lines.append(f"적용 규칙: {r.id} {r.name} — " + ("실행자 조건이라 행동을 실행할 때 판정" if by_actor
                                                             else "판정은 check_rules"))
    for a in onto.actions.values():
        if a.target == c.id:
            lines.append(f"행동: {a.name}({a.id}) — 실행 도구가 규칙을 직접 판정한다")
    lines.append(f"근거: {c.source}")
    return "\n".join(lines)


def _match(term: str, labels: list[str]) -> int:
    """0 정확히 일치, 1 부분 일치, 2 없음."""
    key, labels = normalize(term), [normalize(x) for x in labels]
    if key in labels:
        return 0
    return 1 if any(len(x) >= 2 and (x in key or key in x) for x in labels) else 2


def find_defs(onto: Ontology, term: str) -> list[Metric | Rule | Action]:
    hits = [(_match(term, [m.id, m.name, *m.synonyms]), m) for m in onto.metrics.values()]
    hits += [(_match(term, [r.id, r.name, *r.synonyms]), r) for r in onto.rules.values()]
    hits += [(_match(term, [a.id, a.name, *a.synonyms]), a) for a in onto.actions.values()]
    return [x for score, x in sorted(hits, key=lambda h: h[0]) if score < 2][:MAX_HITS]


def render_metric(onto: Ontology, m: Metric) -> str:
    from ontology_core.semantic import SCHEMA, view_name
    lines = [f"## 지표 {m.name} ({m.id})", f"정의: {m.definition}"]
    if m.synonyms:
        lines.append(f"동의어: {', '.join(m.synonyms)}")
    for v in m.versions:
        until = f"~{v.effective_to}" if v.effective_to else "~ (현재 유효)"
        lines.append(f"- 버전 {v.version} {v.effective_from}{until}" + (f" [{v.rule}]" if v.rule else "")
                     + f": {v.numerator}" + (f" / {v.denominator}" if v.denominator else "")
                     + f", 대상 {SCHEMA}.{view_name(v.over)}" + (f" 중 {v.where}" if v.where else "") + f" (근거 {v.source})")
    lines.append(f"기간 기준: {m.period} — {m.period_basis}")
    lines.append(f"나눌 수 있는 차원: {', '.join(m.dimensions)}")
    if m.ranking:
        lines.append(f"순위: {m.ranking.by}별 순위는 분모 {m.ranking.min_denominator} 미만을 뺀다 ({m.ranking.rule})")
    lines.append("계산: compute_metric (기간에 맞는 버전을 자동으로 고른다)")
    return "\n".join(lines)


def render_rule(onto: Ontology, r: Rule) -> str:
    lines = [f"## 규칙 {r.id} {r.name} ({r.kind})", f"규정: {r.statement}"]
    if r.exception_of:
        lines.append(f"예외: {r.exception_of}의 예외다. {r.exception_of}이(가) 적용되는 행 중 이 규칙의 대상에는 이 조건을 대신 본다")
    for x in onto.rules.values():
        if x.exception_of == r.id:
            lines.append(f"이 규칙의 예외: {x.id} {x.name}")
    for v in r.versions:
        until = f"~{v.effective_to}" if v.effective_to else "~ (현재 유효)"
        params = ", ".join(f"{k}={val}" for k, val in v.params.items())
        lines.append(f"- 버전 {v.version} {v.effective_from}{until}" + (f" [{v.rule}]" if v.rule and v.rule != r.id else "")
                     + (f": {params}" if params else "") + f" (근거 {v.source})")
    for chk in r.checks:
        c = onto.concepts[chk.applies_to]
        basis = f"{chk.basis}의 날짜로 버전 선택" if chk.basis else "기준일로 판정"
        lines.append(f"- 대상 {c.name}({chk.applies_to}), {basis}, 결과 '{chk.outcome}': {chk.message}")
        if chk.when:
            lines.append(f"  적용 조건: {' '.join(chk.when.split())}")
        if chk.require:
            lines.append(f"  지켜야 할 조건: {' '.join(chk.require.split())}")
        if "{actor}" in (chk.require or "") + (chk.when or ""):
            lines.append("  실행자 조건이라 행동을 실행할 때 실행 도구가 판정한다 (check_rules로는 판정하지 않음)")
    lines.append("판정: check_rules")
    return "\n".join(lines)


def render_action(onto: Ontology, a: Action) -> str:
    from ontology_core.action import tool_name
    what = f"만드는 기록: {_label(onto, a.creates)}" if a.creates else f"바꾸는 기록: {_label(onto, a.updates)} (키 입력 {a.key})"
    lines = [f"## 행동 {a.name} ({a.id})", f"설명: {a.statement}", what, "입력:"]
    for p in a.parameters:
        kind = f"{_label(onto, p.concept)}의 키" if p.concept else p.type + (f", {p.min} 이상" if p.min is not None else "")
        extra = ("" if p.required else ", 선택") + (", 기존 값 뒤에 덧붙임" if p.apply == "append" else "")
        lines.append(f"- {p.name} ({kind}{extra}): {p.description}")
    lines.append("실행 환경이 채우는 값: " + ", ".join(f"{k}={v}" for k, v in a.set.items()))
    if a.requires:
        lines.append("바꾸기 전 상태 조건: " + "; ".join(r.message for r in a.requires))
    lines.append("막는 규칙(위반이면 기록하지 않음): " + ", ".join(f"{r} {onto.rules[r].name}" for r in a.block))
    if a.notify:
        lines.append("알리는 규칙(기록하고 알림): " + ", ".join(f"{r} {onto.rules[r].name}" for r in a.notify))
    lines.append(f"실행: {tool_name(a)} (근거 {a.source})")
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
    out = f"정의된 개념 {len(onto.concepts)}개: {names}"
    if onto.metrics:
        out += "\n정의된 지표: " + ", ".join(f"{m.name}({m.id})" for m in onto.metrics.values())
    if onto.rules:
        out += "\n정의된 규칙: " + ", ".join(f"{r.id} {r.name}" for r in onto.rules.values())
    if onto.actions:
        out += "\n정의된 행동: " + ", ".join(f"{a.name}({a.id})" for a in onto.actions.values())
    return out


def lookup(onto: Ontology, term: str) -> str:
    term = term.strip()
    hits = find(onto, term) if term else []
    defs = find_defs(onto, term) if term else []
    if not hits and not defs:
        head = f"'{term}'에 해당하는 개념이 없습니다.\n" if term else ""
        return head + index(onto)
    out = [render(onto, c) for c in hits]
    out += [render_metric(onto, d) if isinstance(d, Metric) else render_action(onto, d) if isinstance(d, Action)
            else render_rule(onto, d) for d in defs]
    return "\n\n".join(out)
