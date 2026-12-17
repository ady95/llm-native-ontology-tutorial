"""정의를 MCP 서버로 내보낸다 (32장). MCP를 지원하는 에이전트라면 어느 프레임워크든 같은 정의와 같은 검증을 쓴다.

    python -m ontology_core.mcp_server --actor EMP-0014          # stdio 서버 (MCP 클라이언트가 띄운다)
    python -m ontology_core.mcp_server --actor EMP-0014 --list   # 내보낼 도구와 입력만 출력

도구
    lookup_ontology      개념·관계·매핑·지표·규칙·행동 정의 조회
    resolve_identifier   식별자를 공식 매핑대로 해석
    compute_metric       공식 지표 계산
    check_rules          규칙 판정 (판정만)
    <행동마다 하나>       actions/*.yaml의 행동. 설명과 입력 스키마를 정의에서 만들고, 실행할 때 규칙을 판정한다

실행자(--actor)는 서버를 띄울 때 정한다. 도구 인자로 받지 않으므로 에이전트가 다른 사람 이름으로 실행할 수 없다.
사내 서비스로 띄울 때는 이 값을 로그인 정보(토큰)에서 읽어야 한다. 이 실습은 stdio로 한 사람이 쓰는 경우만 다룬다.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date, datetime

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from ontology_core.action import describe, execute, input_schema, render as render_action, tool_name
from ontology_core.loader import load
from ontology_core.lookup import lookup
from ontology_core.metric import compute, render as render_metric
from ontology_core.rule import evaluate, find_target, render as render_rules
from ontology_core.semantic import resolve


def _text(desc: str) -> dict:
    return {"type": "string", "description": desc}


def build_tools(onto, actor: str, now: datetime, as_of: datetime) -> dict:
    """도구 이름 → (MCP 도구 정의, 처리 함수)."""
    tools = {}

    def add(name, description, props, required, fn):
        schema = {"type": "object", "properties": props, "required": required}
        tools[name] = (types.Tool(name=name, description=description, inputSchema=schema), fn)

    add("lookup_ontology",
        "회사의 공식 개념 정의를 찾는다. 용어(예: 설비, 정비 이력)를 주면 정의, 동의어, 헷갈리기 쉬운 개념, 관계, 데이터 위치, "
        "지표·규칙·행동 정의를 돌려준다. 빈 문자열이면 정의 목록을 돌려준다.",
        {"term": _text("찾을 용어")}, ["term"], lambda a: lookup(onto, a.get("term", "")))
    add("resolve_identifier",
        "식별자(설비 ID, 자산번호, 라인 ID, 공장 코드, 직원 ID 등)나 이름 일부를 주면 무엇을 가리키는지와 공식 매핑대로 "
        "이어지는 식별자(현재·과거 자산, 라인, 공장 등)를 돌려준다.",
        {"identifier": _text("식별자나 이름")}, ["identifier"], lambda a: resolve(onto, a["identifier"]))

    def metric(a):
        return render_metric(compute(onto, a["metric"], a["period"], a.get("by") or None, int(a.get("top") or 0),
                                     a.get("version") or None))
    add("compute_metric",
        "회사 공식 지표(공식 불량률, 현장 불량률, 생산 수량 등)를 정의된 산식으로 계산한다. period는 '2026-11' 같은 월이나 "
        "'2026-10-01~2026-11-30' 같은 기간이다. by는 나눌 차원(equipment, line, factory 등, 비우면 전체), top은 상위 N개다. "
        "version은 폐지된 기준과 비교할 때만 적는다.",
        {"metric": _text("지표 이름"), "period": _text("기간"), "by": _text("차원"),
         "top": {"type": "integer", "description": "상위 N개 (0이면 전부)"}, "version": _text("비교용 버전")},
        ["metric", "period"], metric)

    def rules(a):
        cid, only = find_target(onto, a["target"])
        day = datetime.combine(date.fromisoformat(a["as_of"]), as_of.time()) if a.get("as_of") else as_of
        new = None
        if a.get("new_record") is not None:
            new = {"requested_by": actor, "requested_at": f"{now:%Y-%m-%d %H:%M:%S}", **a["new_record"]}
        s = date.fromisoformat(a["since"]) if a.get("since") else None
        u = date.fromisoformat(a["until"]) if a.get("until") else None
        findings, checked = evaluate(onto, cid, day, s, u, new, only)
        return render_rules(onto, cid, findings, checked, new, s, u, day)
    add("check_rules",
        "회사 업무 규칙(정비 승인 기준, 긴급 정비 사후 승인, 중복 요청 금지, 요청 권한, 예방정비 주기, 식별자 기준)으로 기록을 "
        "판정한다. target은 개념이나 규칙 이름이다. since·until(YYYY-MM-DD)은 판정할 기록의 기간, as_of는 상태 규칙의 기준일이다. "
        "new_record를 주면 등록하기 전의 기록 하나를 판정한다. 요청자와 요청 시각은 실행자와 지금으로 채운다.",
        {"target": _text("개념이나 규칙 이름"), "since": _text("시작일"), "until": _text("종료일"),
         "as_of": _text("기준일"), "new_record": {"type": "object", "description": "등록 전 기록"}},
        ["target"], rules)

    for act in onto.actions.values():
        s = input_schema(onto, act)
        add(tool_name(act), describe(onto, act), s["properties"], s["required"],
            lambda a, act=act: render_action(onto, execute(onto, act.id, a, actor, now)))
    return tools


def build_server(onto, actor: str, now: datetime, as_of: datetime) -> Server:
    tools = build_tools(onto, actor, now, as_of)
    server = Server("ontology-core")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [t for t, _ in tools.values()]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
        if name not in tools:
            raise ValueError(f"없는 도구: {name}")
        try:  # DB를 쓰는 동기 함수라 스레드에서 돌린다
            text = await anyio.to_thread.run_sync(tools[name][1], arguments or {})
        except Exception as e:  # noqa: BLE001 - 오류 내용을 에이전트에게 돌려준다
            text = f"오류: {e}"
        return [types.TextContent(type="text", text=text)]

    return server


async def serve(server: Server) -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> int:
    ap = argparse.ArgumentParser(description="ontology_core 정의를 MCP 도구로 내보낸다 (stdio)")
    ap.add_argument("--actor", required=True, help="실행자 직원 ID. 행동의 $actor와 check_rules의 요청자가 된다")
    ap.add_argument("--now", default="2026-11-30 23:00:00", help="실행 시각 ($now)")
    ap.add_argument("--as-of", default="2026-11-30 23:59:59", help="상태 규칙의 기준 시각")
    ap.add_argument("--list", action="store_true", help="도구 목록만 출력")
    args = ap.parse_args()
    onto = load(level=5)
    now, as_of = datetime.fromisoformat(args.now), datetime.fromisoformat(args.as_of)
    if args.list:
        for t, _ in build_tools(onto, args.actor, now, as_of).values():
            print(f"{t.name}: {t.description}\n  입력 {json.dumps(t.inputSchema['properties'], ensure_ascii=False)}")
        return 0
    asyncio.run(serve(build_server(onto, args.actor, now, as_of)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
