"""B6 RDF/OWL + Agent, B7 Ontop + Agent — 25장.

B3 에이전트(03_agentic_rag)에서 데이터 도구만 바꾼 구성이다. 모델, 프롬프트 골격, 문서 검색은 같다.
  search_documents            B3와 같은 하이브리드 검색 + 리랭킹
  describe_ontology           어휘(클래스·속성·이름·설명)와 IRI 규칙. B3의 list_tables에 해당
  run_sparql                  SPARQL SELECT/ASK 실행(최대 50행). B3의 run_sql에 해당
  create_maintenance_request  등록 전에 SHACL(shapes/request-shapes.ttl)로 검증. Violation이면 등록하지 않음

두 시스템의 차이는 SPARQL을 받는 쪽뿐이다.
  B6  RdflibStore    build_b6.py가 만든 사본(OWL 2 RL 추론 포함)을 메모리에서 질의
  B7  EndpointStore  Ontop(ontop-ext)이 원천 DB를 실시간으로 질의 (OWL 2 QL 범위의 추론)
"""
from __future__ import annotations

import importlib.util
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import tool
from pyshacl import validate
from rdflib import OWL, RDF, RDFS, Graph, Literal, Namespace, URIRef

from common.database.db import connect
from common.retrieval import hybrid_search

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_spec = importlib.util.spec_from_file_location("b3_agent", ROOT / "implementations" / "03_agentic_rag" / "agent.py")
b3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b3)

MFG = Namespace("https://example.org/ai-mfg/ontology#")
SHP = Namespace("https://example.org/ai-mfg/shapes#")
ID = "https://example.org/ai-mfg/id/"
MAX_ROWS = 50
ONTOLOGY_FILES = [HERE / "ontology" / "mfg.ttl", HERE / "ontology" / "mfg-owl.ttl",
                  *sorted((ROOT / "implementations" / "07_ontop" / "ext").glob("*.ttl"))]
SHAPES = HERE / "shapes" / "request-shapes.ttl"
PREFIXES = f"""PREFIX mfg: <{MFG}>
PREFIX rdfs: <{RDFS}>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""

SYSTEM = """당신은 AI Manufacturing Corp.의 업무 에이전트입니다.
도구를 써서 질문에 답하거나 요청받은 업무를 처리하세요.
- 회사의 규정, 용어 정의, 매뉴얼, 보고서는 search_documents로 찾습니다.
- 생산·품질·정비·자산 데이터는 회사 온톨로지에 있습니다. describe_ontology로 어휘를 확인한 뒤
  run_sparql로 조회합니다. 질의 앞의 접두사(mfg:, rdfs:, xsd:)는 자동으로 붙습니다.
- 정비 요청 등록을 요청받으면 create_maintenance_request를 씁니다.
최종 답은 한국어로, 근거(문서 경로나 조회 결과)와 함께 쓰세요.
오늘은 2026-11-30이며, "지난달"은 2026년 11월입니다.
질문자: {actor}"""
# B3의 SYSTEM과 비교하면 데이터 도구 설명 두 줄만 다르다.


@lru_cache
def ontology_text() -> str:
    g = Graph()
    for f in ONTOLOGY_FILES:
        g.parse(f)

    def name(u):
        return str(u).replace(str(MFG), "mfg:")

    def lab(u):
        return next((str(o) for o in g.objects(u, RDFS.label) if getattr(o, "language", None) == "ko"), "")

    lines = ["[클래스]"]
    classes = sorted({s for s in g.subjects(RDF.type, RDFS.Class)} | {s for s in g.subjects(RDF.type, OWL.Class)}
                     | {s for s in g.subjects(RDFS.subClassOf, None)})
    for c in classes:
        if not str(c).startswith(str(MFG)):
            continue
        sup = ", ".join(name(o) for o in g.objects(c, RDFS.subClassOf) if str(o).startswith(str(MFG)))
        com = next((str(o) for o in g.objects(c, RDFS.comment)), "")
        lines.append(f"- {name(c)} {lab(c)}" + (f" (상위: {sup})" if sup else "") + (f" — {com}" if com else ""))
    lines.append("[속성]")
    props = sorted({s for s in g.subjects(RDF.type, RDF.Property)} | {s for s in g.subjects(RDF.type, OWL.ObjectProperty)}
                   | {s for s in g.subjects(RDF.type, OWL.DatatypeProperty)})
    for p in props:
        if not str(p).startswith(str(MFG)):
            continue
        dom = ", ".join(name(o) for o in g.objects(p, RDFS.domain))
        rng = ", ".join(name(o).replace("http://www.w3.org/2001/XMLSchema#", "xsd:") for o in g.objects(p, RDFS.range))
        com = next((str(o) for o in g.objects(p, RDFS.comment)), "")
        lines.append(f"- {name(p)} {lab(p)} [{dom} → {rng}]" + (f" — {com}" if com else ""))
    lines.append("[개체 IRI 규칙]")
    lines.append(f"<{ID}종류/코드> 형식. 종류: factory(F100), line(L-01), equipment(E-101), asset(EQ-000101), "
                 "part, mo(MO-00001), employee, dept, run(생산 실적), insp(검사), request(RQ-0001)")
    lines.append("모든 개체는 mfg:code로 코드 문자열을 가진다(생산 실적·검사 제외). 공장은 mfg:erpCode(F100)와 "
                 "mfg:mesCode(PT)를 함께 가진다.")
    return "\n".join(lines)


class RdflibStore:
    """B6: 사본 + OWL 2 RL 추론 결과를 메모리에 올려 질의한다."""

    def __init__(self, path: Path = HERE / "data" / "mfg-b6.nt"):
        t = time.perf_counter()
        self.g = Graph()
        self.g.parse(path, format="nt")
        self.load_s = round(time.perf_counter() - t, 1)

    def select(self, q: str) -> tuple[list[str], list[list]]:
        res = self.g.query(q)
        if res.type == "ASK":
            return ["ask"], [[res.askAnswer]]
        cols = [str(v) for v in res.vars]
        return cols, [[r[v] for v in res.vars] for r in res]

    def construct(self, q: str) -> Graph:
        return self.g.query(q).graph


class EndpointStore:
    """B7: Ontop SPARQL 엔드포인트. 원천 DB를 실시간으로 본다."""

    def __init__(self, url: str | None = None):
        self.url = url or os.getenv("ONTOP_EXT_URL", f"http://localhost:{os.getenv('ONTOP_EXT_PORT', '8081')}")

    def _post(self, q: str, accept: str) -> bytes:
        data = urllib.parse.urlencode({"query": q}).encode()
        for attempt in range(3):
            req = urllib.request.Request(self.url + "/sparql", data=data, method="POST")
            req.add_header("Accept", accept)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                # 21-3에서 본 현상: SQL 오류 직후 같은 연결의 다음 질의가 잠시 실패한다. 잠깐 쉬고 다시 시도한다
                if "current transaction is aborted" in body and attempt < 2:
                    time.sleep(3)
                    continue
                raise RuntimeError(body[:600]) from None
        raise RuntimeError("재시도 실패")

    def select(self, q: str) -> tuple[list[str], list[list]]:
        body = json.loads(self._post(q, "application/sparql-results+json"))
        if "boolean" in body:
            return ["ask"], [[body["boolean"]]]
        cols = body["head"]["vars"]
        return cols, [[b.get(c, {}).get("value") for c in cols] for b in body["results"]["bindings"]]

    def construct(self, q: str) -> Graph:
        g = Graph()
        g.parse(data=self._post(q, "text/turtle").decode("utf-8"), format="turtle")
        return g


def neighborhood_query(asset: str, emp: str) -> str:
    """요청 검증에 필요한 주변 데이터만 가져온다: 자산 상태·후속 자산, 설비의 공장, 요청자 소속, 같은 자산의 요청."""
    a, e = f"<{ID}asset/{asset}>", f"<{ID}employee/{emp}>"
    return PREFIXES + f"""
CONSTRUCT {{
  {a} a mfg:Asset ; mfg:code ?ac ; mfg:assetStatus ?st ; mfg:replacedBy ?nx . ?nx mfg:code ?nxc .
  ?eq mfg:currentAsset {a} ; mfg:inLine ?l . ?l mfg:inFactory ?f .
  {e} mfg:code ?ec ; mfg:inDepartment ?d ; mfg:role ?role . ?d mfg:departmentOf ?df ; mfg:code ?dc .
  ?r a mfg:MaintenanceRequest ; mfg:onAsset {a} ; mfg:requestStatus ?rs ; mfg:code ?rc .
}} WHERE {{
  {{ {a} a mfg:Asset ; mfg:code ?ac ; mfg:assetStatus ?st .
     OPTIONAL {{ {a} mfg:replacedBy ?nx . ?nx mfg:code ?nxc }} }}
  UNION {{ ?eq mfg:currentAsset {a} ; mfg:inLine ?l . ?l mfg:inFactory ?f }}
  UNION {{ {e} mfg:code ?ec ; mfg:inDepartment ?d ; mfg:role ?role . ?d mfg:code ?dc .
           OPTIONAL {{ ?d mfg:departmentOf ?df }} }}
  UNION {{ ?r a mfg:MaintenanceRequest ; mfg:onAsset {a} ; mfg:requestStatus ?rs ; mfg:code ?rc }}
}}"""


def check_request(store, asset: str, emp: str, cost: int) -> tuple[bool, list[str], list[str]]:
    """(통과 여부, 위반 메시지, 경고 메시지)."""
    data = store.construct(neighborhood_query(asset, emp))
    p = URIRef(f"{ID}proposed/{uuid.uuid4().hex[:8]}")
    data.add((p, RDF.type, SHP.ProposedRequest))
    data.add((p, MFG.onAsset, URIRef(f"{ID}asset/{asset}")))
    data.add((p, MFG.requestedBy, URIRef(f"{ID}employee/{emp}")))
    data.add((p, MFG.estimatedCostKrw, Literal(int(cost))))
    _ok, report, _text = validate(data, shacl_graph=str(SHAPES), advanced=True, allow_warnings=True)
    sh = Namespace("http://www.w3.org/ns/shacl#")
    viol, warn = [], []
    for r in report.subjects(RDF.type, sh.ValidationResult):
        msg = str(report.value(r, sh.resultMessage))
        (warn if report.value(r, sh.resultSeverity) == sh.Warning else viol).append(msg)
    return not viol, viol, warn


class SemanticAgent(b3.Agent):
    def __init__(self, store, shacl: bool = True, max_steps: int = 30):
        super().__init__(max_steps)
        self.store, self.shacl = store, shacl
        self.gate_log: list[dict] = []

    def system_prompt(self, actor: str) -> str:
        return SYSTEM.format(actor=actor)

    def _tools(self, emp_id: str, actions: list):
        store, shacl, gate_log = self.store, self.shacl, self.gate_log

        @tool
        def search_documents(query: str) -> str:
            """회사 문서(규정, 용어집, 설비 매뉴얼, 월간 보고서, 공지)를 검색해 관련 부분 5개를 돌려준다."""
            return "\n\n".join(c.cite() for c in hybrid_search(query, 5))

        @tool
        def describe_ontology() -> str:
            """회사 온톨로지의 클래스와 속성(이름, 설명, 도메인→범위)과 개체 IRI 규칙을 돌려준다."""
            return ontology_text()

        @tool
        def run_sparql(query: str) -> str:
            """SPARQL SELECT 또는 ASK 질의를 실행해 결과를 돌려준다(최대 50행). 접두사 mfg:, rdfs:, xsd:는 자동으로 붙는다."""
            q = query.strip()
            if not any(k in q.upper() for k in ("SELECT", "ASK")) or any(
                    k in q.upper() for k in ("INSERT", "DELETE", "LOAD", "CLEAR", "DROP")):
                return "오류: SELECT 또는 ASK 질의만 실행할 수 있습니다."
            try:
                cols, rows = store.select(PREFIXES + q)
            except Exception as e:  # noqa: BLE001 - 오류를 에이전트에게 돌려준다
                return f"SPARQL 오류: {str(e)[:600]}"
            out = ["\t".join(cols)] + ["\t".join(str(v) for v in r) for r in rows[:MAX_ROWS]]
            if len(rows) > MAX_ROWS:
                out.append(f"... ({MAX_ROWS}행까지만 표시)")
            return "\n".join(out)

        @tool
        def create_maintenance_request(asset_id: str, reason: str, estimated_cost_krw: int) -> str:
            """정비 요청을 등록한다. asset_id는 ERP 자산번호(EQ-xxxxxx)다. 등록 전에 회사 규칙으로 검증한다."""
            warn: list[str] = []
            if shacl:
                ok, viol, warn = check_request(store, asset_id, emp_id, estimated_cost_krw)
                gate_log.append({"asset_id": asset_id, "ok": ok, "violations": viol, "warnings": warn})
                if not ok:
                    return "등록하지 않음. 규칙 검증 위반: " + " / ".join(viol)
            request_id = f"AG-{uuid.uuid4().hex[:6].upper()}"
            with connect() as conn, conn.cursor() as cur:
                cur.execute("""INSERT INTO cmms.maintenance_request VALUES
                               (%s, %s, %s, '2026-11-30 23:00:00', %s, %s, 'OPEN')""",
                            (request_id, asset_id, emp_id, reason, estimated_cost_krw))
                conn.commit()
            actions.append({"action": "create_maintenance_request", "request_id": request_id,
                            "asset_id": asset_id, "estimated_cost_krw": estimated_cost_krw,
                            "requested_by": emp_id})
            note = (" 주의: " + " / ".join(warn)) if warn else ""
            return f"정비 요청 {request_id} 등록 완료 (자산 {asset_id}).{note}"

        return [search_documents, describe_ontology, run_sparql, create_maintenance_request]

    def answer(self, question: str, actor: str | None = None) -> dict:
        self.gate_log.clear()
        r = super().answer(question, actor)
        r["gate"] = list(self.gate_log)
        return r
