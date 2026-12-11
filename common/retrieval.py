"""문서 청킹과 검색: 벡터 검색, BM25 키워드 검색, 하이브리드(RRF), 리랭킹.

B1(Basic RAG)과 B3(Agentic RAG)가 같은 검색기를 쓴다. 검색 품질 차이가 아니라
시스템 구조의 차이를 비교하기 위해서다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from common.database.db import connect
from common.llm.client import embed, rerank, rerank_available

DOCS_DIR = Path(__file__).resolve().parents[1] / "datasets" / "manufacturing" / "generated" / "documents"


@dataclass
class Chunk:
    chunk_id: str
    doc_path: str
    title: str
    content: str            # 머리말(문서 제목·버전·상태) + 본문

    def cite(self) -> str:
        return f"[{self.doc_path}] {self.content}"


# ---------- 청킹 ----------
def parse_front_matter(text: str) -> tuple[dict, str]:
    meta = {}
    if text.startswith("---"):
        head, body = text[3:].split("---", 1)
        for line in head.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
        return meta, body.strip()
    return meta, text


def chunk_documents(docs_dir: Path = DOCS_DIR) -> list[Chunk]:
    """Markdown 문서를 '## ' 절 단위로 나눈다. 각 청크 앞에 문서 제목, 버전, 상태를 붙인다."""
    chunks = []
    for path in sorted(docs_dir.rglob("*.md")):
        rel = path.relative_to(docs_dir).as_posix()
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        header = f"문서: {meta.get('title', rel)}"
        if meta.get("version"):
            header += f" (v{meta['version']}"
            header += f", 시행 {meta['effective']}" if meta.get("effective") else ""
            header += ")"
        header += f" / 상태: {meta.get('status', '')}"
        sections = re.split(r"\n(?=## )", body)
        for i, sec in enumerate(sections):
            sec = sec.strip()
            if sec:
                chunks.append(Chunk(f"{rel}#{i}", rel, meta.get("title", rel), f"{header}\n{sec}"))
    return chunks


# ---------- 색인 ----------
def build_index(chunks: list[Chunk]) -> None:
    vectors = embed([c.content for c in chunks])
    with connect() as conn, conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute("DROP SCHEMA IF EXISTS rag CASCADE")
        cur.execute("CREATE SCHEMA rag")
        cur.execute("""CREATE TABLE rag.chunks (
            chunk_id TEXT PRIMARY KEY, doc_path TEXT, title TEXT, content TEXT, embedding vector)""")
        for c, v in zip(chunks, vectors):
            cur.execute("INSERT INTO rag.chunks VALUES (%s, %s, %s, %s, %s::vector)",
                        (c.chunk_id, c.doc_path, c.title, c.content, str(v)))
        conn.commit()


@lru_cache
def all_chunks() -> tuple[Chunk, ...]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT chunk_id, doc_path, title, content FROM rag.chunks ORDER BY chunk_id")
        return tuple(Chunk(*row) for row in cur.fetchall())


# ---------- 벡터 검색 ----------
def vector_search(query: str, k: int) -> list[Chunk]:
    q = embed([query])[0]
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT chunk_id, doc_path, title, content FROM rag.chunks
                       ORDER BY embedding <=> %s::vector LIMIT %s""", (str(q), k))
        return [Chunk(*row) for row in cur.fetchall()]


# ---------- BM25 키워드 검색 ----------
def tokenize(text: str) -> list[str]:
    """영문·숫자 토큰(E-101, SM-200 등)은 그대로, 한글은 어절과 2글자 조각(bigram)으로 나눈다."""
    text = text.lower()
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text)
    for word in re.findall(r"[가-힣]+", text):
        tokens.append(word)
        tokens += [word[i:i + 2] for i in range(len(word) - 1)]
    return tokens


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.tfs = [Counter(tokenize(d)) for d in docs]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg = sum(self.lens) / len(self.lens)
        df = Counter(t for tf in self.tfs for t in tf)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for tf, ln in zip(self.tfs, self.lens):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out


@lru_cache
def bm25_index() -> BM25:
    return BM25([c.content for c in all_chunks()])


def keyword_search(query: str, k: int) -> list[Chunk]:
    chunks = all_chunks()
    scores = bm25_index().scores(query)
    order = sorted(range(len(chunks)), key=lambda i: -scores[i])
    return [chunks[i] for i in order[:k] if scores[i] > 0]


# ---------- 하이브리드 + 리랭킹 ----------
def hybrid_search(query: str, k: int, candidates: int = 20, use_rerank: bool = True) -> list[Chunk]:
    """벡터 검색과 BM25 결과를 RRF(Reciprocal Rank Fusion)로 합치고, 리랭커로 다시 정렬한다."""
    fused: dict[str, float] = {}
    by_id: dict[str, Chunk] = {}
    for results in (vector_search(query, candidates), keyword_search(query, candidates)):
        for rank, c in enumerate(results):
            fused[c.chunk_id] = fused.get(c.chunk_id, 0.0) + 1 / (60 + rank + 1)
            by_id[c.chunk_id] = c
    pool = [by_id[i] for i in sorted(fused, key=lambda i: -fused[i])[:candidates]]
    if use_rerank and rerank_available() and pool:
        ranked = rerank(query, [c.content for c in pool], top_n=k)
        return [pool[i] for i, _ in ranked]
    return pool[:k]
