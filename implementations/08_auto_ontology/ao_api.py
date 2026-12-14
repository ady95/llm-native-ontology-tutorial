"""Auto Ontology 공개 API(Next.js, AO_PORT) 클라이언트 — 20장.

    python ao_api.py token              # 관리자로 로그인해 API 토큰을 만들고 upstream/.ao_api_token에 저장
    python ao_api.py ask "지난달 평택공장의 총 생산 수량은?"

- API 토큰은 로그인 세션으로만 만들 수 있다(토큰이 토큰을 만들 수 없다). 웹 UI의 사용자 메뉴,
  API Tokens에서 만드는 것과 같다. 관리자 계정은 make_env.py가 upstream/.env에 적어 둔 값이다.
- 토큰은 소유자의 권한으로 동작한다. 실습이 끝나면 웹 UI에서 지운다.
- 질문은 POST /api/chat/completions (SSE 스트림). 답, 실행한 SQL, 결과 행, 단계 기록을 돌려준다.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
UP_ENV = dotenv_values(HERE / "upstream" / ".env")
ROOT_ENV = dotenv_values(HERE.parents[1] / ".env")
BASE = f"http://localhost:{os.getenv('AO_PORT') or ROOT_ENV.get('AO_PORT') or '3110'}"
TOKEN_FILE = HERE / "upstream" / ".ao_api_token"


def make_token(name: str = "tutorial-ch20", days: int = 30) -> str:
    s = requests.Session()
    s.headers["Origin"] = BASE  # Better Auth는 Origin이 APP_URL과 같아야 한다
    r = s.post(f"{BASE}/api/auth/sign-in/email", timeout=30, json={
        "email": UP_ENV["AUTO_ONTOLOGY_ADMIN_EMAIL"], "password": UP_ENV["AUTO_ONTOLOGY_ADMIN_PASSWORD"]})
    r.raise_for_status()
    r = s.post(f"{BASE}/api/api-tokens", json={"name": name, "expires_in_days": days}, timeout=30)
    r.raise_for_status()
    body = r.json()
    token = body.get("token") or body.get("key")
    if not token:
        raise SystemExit(f"응답에 토큰이 없습니다: {sorted(body)}")
    TOKEN_FILE.write_text(token, encoding="utf-8")
    os.chmod(TOKEN_FILE, 0o600)
    return token


def session() -> requests.Session:
    s = requests.Session()
    s.headers["x-api-key"] = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return s


def ask(question: str, s: requests.Session | None = None, timeout: int = 900) -> dict:
    """질문 하나를 보내고 스트림을 끝까지 읽는다."""
    s = s or session()
    t0 = time.perf_counter()
    out = {"answer": None, "sql": [], "steps": [], "error": None}
    with s.post(f"{BASE}/api/chat/completions", json={"question": question},
                stream=True, timeout=timeout) as r:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            payload = line.removeprefix("data:").strip()
            if payload == "[DONE]":
                break
            ev = json.loads(payload)
            if ev["type"] == "step" and ev.get("phase") == "end":
                out["steps"].append(ev.get("node"))
            elif ev["type"] == "sql":
                out["sql"].append(ev.get("sql") or ev.get("content"))
            elif ev["type"] == "result":
                out["answer"] = ev["answer"]
            elif ev["type"] == "error":
                out["error"] = ev.get("message")
    out["latency_s"] = round(time.perf_counter() - t0, 1)
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["token"]:
        make_token()
        print(f"토큰 저장: {TOKEN_FILE.relative_to(HERE)}")
    elif sys.argv[1:2] == ["ask"]:
        res = ask(" ".join(sys.argv[2:]))
        a = res["answer"] or {}
        print(json.dumps({"response": a.get("response"), "sql_code": a.get("sql_code"),
                          "rows": (a.get("sql_response_from_db") or [])[:10], "steps": res["steps"],
                          "error": res["error"], "latency_s": res["latency_s"]}, ensure_ascii=False, indent=2))
    else:
        print(__doc__)
