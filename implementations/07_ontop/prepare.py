"""Ontop 실행 준비 — 16-2.

    python implementations/07_ontop/prepare.py
    docker compose --profile ontop up -d ontop

1) PostgreSQL JDBC 드라이버를 jdbc/ 에 내려받는다 (Ontop 이미지에는 들어 있지 않다).
2) 12장 어휘(mfg.ttl)와 13장 OWL 공리(mfg-owl.ttl)를 합쳐 input/ontology.ttl 을 만든다.
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

from rdflib import Graph

HERE = Path(__file__).resolve().parent
ONTO = HERE.parent / "06_rdf_owl" / "ontology"
JDBC_VERSION = "42.7.15"
JDBC_URL = f"https://repo1.maven.org/maven2/org/postgresql/postgresql/{JDBC_VERSION}/postgresql-{JDBC_VERSION}.jar"


def main() -> None:
    jdbc = HERE / "jdbc" / f"postgresql-{JDBC_VERSION}.jar"
    if not jdbc.exists():
        jdbc.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(JDBC_URL, jdbc)
    print(f"JDBC 드라이버: {jdbc.relative_to(HERE)} ({jdbc.stat().st_size / 1024:,.0f} KB)")

    g = Graph()
    for f in ("mfg.ttl", "mfg-owl.ttl"):
        g.parse(ONTO / f)
    out = HERE / "input" / "ontology.ttl"
    g.serialize(out, format="turtle")
    print(f"온톨로지: {out.relative_to(HERE)} (트리플 {len(g)}개)")


if __name__ == "__main__":
    main()
