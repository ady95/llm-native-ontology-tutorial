"""정의를 MCP 서버로 내보낸다 (32장). 35장부터는 함수 등록부(registry.py)의 함수를 그대로 내보낸다.
MCP를 지원하는 에이전트라면 어느 프레임워크든 같은 정의와 같은 검증을 쓴다.

    python -m ontology_core.mcp_server --actor EMP-0014                    # stdio 서버, 프로필 b9 (MCP 클라이언트가 띄운다)
    python -m ontology_core.mcp_server --actor EMP-0014 --profile mvo5     # 32장 MVO-5의 도구만
    python -m ontology_core.mcp_server --actor EMP-0014 --profile b9-gov   # 36장 거버넌스 실행기로 실행
    python -m ontology_core.mcp_server --actor EMP-0014 --list             # 내보낼 도구와 입력만 출력

프로필은 registry.py를 본다. 에이전트 도구(LangChain)와 MCP 도구가 같은 등록부에서 나오므로 설명과 입력 형식이 같다.

실행자(--actor)는 서버를 띄울 때 정한다. 도구 인자로 받지 않으므로 에이전트가 다른 사람 이름으로 실행할 수 없다.
사내 서비스로 띄울 때는 이 값을 로그인 정보(토큰)에서 읽어야 한다. 이 실습은 stdio로 한 사람이 쓰는 경우만 다룬다.
"""
from __future__ import annotations

import argparse
import asyncio
import uuid
import json
import sys
from datetime import datetime

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from ontology_core.loader import load
from ontology_core.registry import PROFILES, Context, ch32_view, functions


def build_tools(onto, actor: str, now: datetime, as_of: datetime, profile: str = "b9") -> dict:
    """도구 이름 → (MCP 도구 정의, 처리 함수)."""
    view = ch32_view(onto) if profile == "mvo5" else onto
    # b9-gov(36장): 행동을 거버넌스 실행기로 실행한다. 서버 프로세스 하나를 세션 하나로 보고 멱등 키를 만든다
    ctx = Context(actor, now, as_of, governed=profile == "b9-gov",
                  session=f"MCP-{uuid.uuid4().hex[:12]}" if profile == "b9-gov" else None)
    tools = {}
    for f in functions(onto, profile):
        tool = types.Tool(name=f.name, description=f.description, inputSchema=f.schema())
        tools[f.name] = (tool, lambda a, f=f: f.handler(view, f.args(**a).model_dump(exclude_unset=True), ctx))
    return tools


def build_server(onto, actor: str, now: datetime, as_of: datetime, profile: str = "b9") -> Server:
    tools = build_tools(onto, actor, now, as_of, profile)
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
    ap.add_argument("--profile", default="b9", choices=PROFILES, help="내보낼 도구 묶음 (registry.py)")
    ap.add_argument("--list", action="store_true", help="도구 목록만 출력")
    args = ap.parse_args()
    onto = load(level=5)
    now, as_of = datetime.fromisoformat(args.now), datetime.fromisoformat(args.as_of)
    if args.list:
        for t, _ in build_tools(onto, args.actor, now, as_of, args.profile).values():
            print(f"{t.name}: {t.description}\n  입력 {json.dumps(t.inputSchema.get('properties', {}), ensure_ascii=False)}")
        return 0
    asyncio.run(serve(build_server(onto, args.actor, now, as_of, args.profile)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
