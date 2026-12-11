"""LLM, 임베딩, 리랭커 클라이언트.

책의 표준 구성은 OpenAI API다. OpenAI 호환 엔드포인트(사내 프록시, 자체 호스팅 모델)도
환경 변수만 바꿔 쓸 수 있다.

    OPENAI_API_KEY, OPENAI_BASE_URL(선택), OPENAI_MODEL      채팅 모델
    EMBED_API_KEY(선택), EMBED_BASE_URL(선택), EMBED_MODEL   임베딩 모델 (기본: OpenAI)
    RERANK_BASE_URL(선택), RERANK_MODEL                      리랭커 (/v1/rerank 호환 API)

모든 실습 코드는 temperature를 지정하지 않는다. 일부 모델과 엔드포인트가 지원하지 않기 때문이다.
결과의 흔들림은 반복 실행으로 확인한다.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import requests
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def chat_model() -> str:
    return os.environ["OPENAI_MODEL"]


@lru_cache
def chat_client() -> OpenAI:
    return OpenAI(timeout=180)          # OPENAI_API_KEY, OPENAI_BASE_URL 자동 사용


@lru_cache
def embed_client() -> OpenAI:
    base = os.getenv("EMBED_BASE_URL")
    key = os.getenv("EMBED_API_KEY") or os.getenv("OPENAI_API_KEY")
    return OpenAI(base_url=base, api_key=key, timeout=120) if base else OpenAI(api_key=key, timeout=120)


def embed(texts: list[str], batch: int = 32) -> list[list[float]]:
    model = os.getenv("EMBED_MODEL", "text-embedding-3-small")
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        resp = embed_client().embeddings.create(model=model, input=texts[i:i + batch],
                                                encoding_format="float")
        out += [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
    return out


def rerank_available() -> bool:
    return bool(os.getenv("RERANK_BASE_URL"))


def rerank(query: str, documents: list[str], top_n: int) -> list[tuple[int, float]]:
    """(원래 인덱스, 점수) 목록을 점수 내림차순으로 돌려준다."""
    base = os.environ["RERANK_BASE_URL"].rstrip("/").removesuffix("/v1")
    headers = {}
    if os.getenv("RERANK_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['RERANK_API_KEY']}"
    r = requests.post(f"{base}/v1/rerank", headers=headers, timeout=60,
                      json={"model": os.getenv("RERANK_MODEL", ""), "query": query,
                            "documents": documents, "top_n": top_n})
    r.raise_for_status()
    return [(x["index"], x["relevance_score"]) for x in r.json()["results"]]
