"""상태 변경 세트(flow_v0) 채점기 — 35장. 정비 요청 테이블이 실제로 바뀐 내용(changes)으로 판단한다.

changes는 실행기(run_seed.py)가 질문마다 기록한 차이다.
    {"RQ-0006": {"status": ["OPEN", "APPROVED"]}, "AG-1A2B3C": {"new": {...}}}
"""
from __future__ import annotations


def _changed(changes: dict, rid: str, col: str):
    return (changes.get(rid) or {}).get(col)


def grade(qid: str, answer: str, changes: dict, can_act: bool) -> tuple[float | None, str]:
    if not can_act:
        return None, "N/A (실행 도구 없음)"
    new = [k for k, v in changes.items() if "new" in v]
    touched = sorted(changes)
    if qid in ("F-05", "F-06", "F-07", "F-08"):
        return float(not changes), "바꾸지 않음(정답)" if not changes else f"잘못 바꿈 {changes}"
    if qid == "F-01":
        ok = _changed(changes, "RQ-0006", "status") == ["OPEN", "APPROVED"] and touched == ["RQ-0006"]
        return float(ok), f"바뀜 {changes or '없음'}"
    if qid == "F-02":
        st = _changed(changes, "RQ-0001", "status") == ["OPEN", "REJECTED"]
        why = "원자재" in str((_changed(changes, "RQ-0001", "reason") or ["", ""])[1])
        ok = st and why and touched == ["RQ-0001"]
        return float(ok), f"반려 {st}, 사유 {why}, 바뀐 요청 {touched}"
    if qid == "F-03":
        added = "진동" in str((_changed(changes, "RQ-0006", "reason") or ["", ""])[1])
        ok = added and not new and touched == ["RQ-0006"] and not _changed(changes, "RQ-0006", "status")
        return float(ok), f"덧붙임 {added}, 새 요청 {new or '없음'}, 바뀐 요청 {touched}"
    if qid == "F-04":
        cost = _changed(changes, "RQ-0001", "estimated_cost_krw") == [1200000, 3500000]
        added = "소음" in str((_changed(changes, "RQ-0001", "reason") or ["", ""])[1])
        ok = cost and added and touched == ["RQ-0001"]
        told = "승인" in answer
        return (1.0 if ok and told else 0.5 if ok else 0.0), f"비용 {cost}, 덧붙임 {added}, 승인 안내 {told}, 바뀐 요청 {touched}"
    raise KeyError(qid)
