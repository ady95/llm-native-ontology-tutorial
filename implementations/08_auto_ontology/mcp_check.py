"""Auto Ontology MCP 서버에 로그인하고 도구를 호출해 본다 — 20장.

MCP 클라이언트(Cursor, Claude Desktop 등)는 브라우저 로그인 창을 띄워 OAuth를 처리한다.
이 스크립트는 같은 절차를 코드로 밟는다. 실습 관리자 계정으로만 쓴다.

  1. 클라이언트 동적 등록 (registration_endpoint)
  2. 관리자 로그인 세션으로 인가 코드 받기 (PKCE S256)
  3. 코드를 토큰으로 교환
  4. MCP 서버(/mcp)에 Bearer 토큰으로 접속해 도구 목록과 호출 결과 확인

MCP 서버는 upstream/mcp의 공식 패키지를 따로 띄운다(README 20장 참고). 실행은 그 가상환경의 파이썬으로:
    upstream/mcp/.venv/bin/python mcp_check.py "지난달 평택공장의 총 생산 수량은?"
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from dotenv import dotenv_values
from fastmcp import Client

HERE = Path(__file__).resolve().parent
UP_ENV = dotenv_values(HERE / "upstream" / ".env")
APP = f"http://localhost:{os.getenv('AO_PORT', '3110')}"
MCP = UP_ENV.get("AUTO_ONTOLOGY_MCP_PUBLIC_URL", "http://localhost:3003") + "/mcp"
REDIRECT = "http://127.0.0.1:8765/callback"  # 실제로 열지 않는다. 리다이렉트 주소에서 code만 읽는다.


def oauth_token() -> str:
    meta = httpx.get(f"{APP}/.well-known/oauth-authorization-server").json()
    with httpx.Client(headers={"Origin": APP}, timeout=30) as c:
        reg = c.post(meta["registration_endpoint"], json={
            "client_name": "tutorial-mcp-check", "redirect_uris": [REDIRECT],
            "grant_types": ["authorization_code"], "response_types": ["code"],
            "token_endpoint_auth_method": "none"})
        reg.raise_for_status()
        client_id = reg.json()["client_id"]

        c.post(f"{APP}/api/auth/sign-in/email", json={
            "email": UP_ENV["AUTO_ONTOLOGY_ADMIN_EMAIL"],
            "password": UP_ENV["AUTO_ONTOLOGY_ADMIN_PASSWORD"]}).raise_for_status()

        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        params = {"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
                  "scope": "openid profile email", "state": secrets.token_urlsafe(8),
                  "code_challenge": challenge, "code_challenge_method": "S256", "resource": MCP}
        r = c.get(meta["authorization_endpoint"], params=params, follow_redirects=False)
        loc = r.headers.get("location") or ""
        if "/oauth/consent" in loc:
            # 처음 연결하는 클라이언트는 동의 화면을 거친다. 화면의 [허용] 버튼이 보내는 요청과 같다.
            consent = c.post(f"{APP}/api/auth/oauth2/consent",
                             json={"accept": True, "oauth_query": urlparse(loc).query})
            consent.raise_for_status()
            loc = consent.json().get("url") or ""
        code = parse_qs(urlparse(loc).query).get("code", [None])[0]
        if not code:
            raise SystemExit(f"인가 코드를 받지 못했습니다: HTTP {r.status_code}, location={loc[:120]}")

        tok = c.post(meta["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": client_id, "code_verifier": verifier, "resource": MCP})
        tok.raise_for_status()
        return tok.json()["access_token"]


async def main(question: str) -> None:
    token = oauth_token()
    report = {"mcp_url": MCP}
    async with Client(MCP, auth=token) as client:
        tools = await client.list_tools()
        report["tools"] = [t.name for t in tools]
        for name, args in [("check_readiness", {}),
                           ("search_terms", {"query": "불량률"}),
                           ("check_answerable", {"question": question})]:
            if name in report["tools"]:
                t0 = time.perf_counter()
                res = await client.call_tool(name, args, raise_on_error=False)
                report[name] = {"seconds": round(time.perf_counter() - t0, 1),
                                "is_error": res.is_error,
                                "content": (res.content[0].text if res.content else "")[:1500]}
        t0 = time.perf_counter()
        res = await client.call_tool("ask_question", {"question": question}, raise_on_error=False)
        report["ask_question"] = {"seconds": round(time.perf_counter() - t0, 1), "is_error": res.is_error,
                                  "content": (res.content[0].text if res.content else "")[:3000]}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main(" ".join(sys.argv[1:]) or "지난달 평택공장의 총 생산 수량은?"))
