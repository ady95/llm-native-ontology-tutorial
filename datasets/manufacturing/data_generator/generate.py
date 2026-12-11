"""AI Manufacturing Corp. 공통 실습 데이터셋 생성기.

같은 seed와 scale이면 항상 같은 데이터가 나온다(파일 해시까지 동일).

사용:
    python -m datasets.manufacturing.data_generator.generate --scale 0.1 --seed 20261130

출력 (기본: datasets/manufacturing/generated/):
    csv/<schema>.<table>.csv   DB 적재용 데이터
    documents/**.md            업무 규정, 용어집, 설비 매뉴얼, 월간 보고서
    business_rules.yaml        비즈니스 규칙 (원본: business_rules/rules.yaml 복사)
    anomalies.json             의도적으로 심은 의미 불일치·오류 목록 (평가용, 에이전트에게 주지 않는다)
    ground_truth.json          공통 질문의 정답 (평가용, 에이전트에게 주지 않는다)
    manifest.json              버전, seed, 기준 일시, 테이블별 건수와 해시
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import documents
from .model import (
    APPROVAL_THRESHOLD_V1, APPROVAL_THRESHOLD_V2, APPROVAL_V2_FROM, AS_OF, COMPONENTS,
    DATASET_VERSION, DEFAULT_SEED, DEFECT_CODES, E305_LAST_PM, EQUIPMENT_TYPES, FACTORIES,
    FULL_PRODUCTION_EVENTS, LINE_LAYOUT, LINE_NAMES, MIN_INSPECTIONS_FOR_RANKING, PERIOD_END,
    PERIOD_START, PLANTED, PM_INTERVAL_DAYS, PRODUCT_CATEGORIES, QUALITY_METRIC_V2_FROM,
    REPLACED_EQUIPMENT, TARGET_MONTH, TYPE_COMPONENTS, erp_asset_id, mes_equipment_id,
)

BASE_DIR = Path(__file__).resolve().parent.parent
SURNAMES = list("김이박최정강조윤장임한오서신권황안송류홍")
GIVEN = ["민준", "서연", "도윤", "지우", "하준", "서윤", "은우", "지민", "시우", "수아",
         "예준", "하은", "유준", "지아", "현우", "채원", "준서", "다은", "건우", "소율"]


class Builder:
    def __init__(self, seed: int, scale: float):
        self.rng = random.Random(seed)
        self.seed, self.scale = seed, scale
        self.tables: dict[str, list[dict]] = defaultdict(list)
        self.anomalies: list[dict] = []
        self.equipment: list[dict] = []   # 생성 중 참조용 설비 정보

    # ---------- 마스터 데이터 ----------
    def build_master(self):
        t, rng = self.tables, self.rng
        for code, name, region, _, _ in FACTORIES:
            t["erp.factory"].append({"factory_code": code, "factory_name": name, "region": region})

        # 부서와 직원
        t["erp.department"] += [
            {"dept_code": "HQ-QA", "dept_name": "품질관리부", "factory_code": ""},
            {"dept_code": "HQ-PE", "dept_name": "생산기술부", "factory_code": ""},
        ]
        emp_no = 0
        self.staff: dict[tuple[str, str], list[str]] = defaultdict(list)

        def hire(dept, role, n, factory):
            nonlocal emp_no
            for _ in range(n):
                emp_no += 1
                emp_id = f"EMP-{emp_no:04d}"
                name = rng.choice(SURNAMES) + rng.choice(GIVEN)
                t["erp.employee"].append({"emp_id": emp_id, "emp_name": name,
                                          "dept_code": dept, "role": role})
                self.staff[(factory, role)].append(emp_id)

        hire("HQ-QA", "MANAGER", 1, "HQ")
        hire("HQ-QA", "ENGINEER", 2, "HQ")
        hire("HQ-PE", "ENGINEER", 2, "HQ")
        for code, name, _, _, _ in FACTORIES:
            for suffix, dname, roles in [
                ("PRD", "생산팀", [("OPERATOR", 4), ("MANAGER", 1)]),
                ("QC", "품질팀", [("INSPECTOR", 3)]),
                ("MNT", "설비관리팀", [("ENGINEER", 3), ("MANAGER", 1)]),
                ("OFF", "공장장실", [("PLANT_MANAGER", 1)]),
            ]:
                dept = f"{code}-{suffix}"
                t["erp.department"].append({"dept_code": dept, "dept_name": dname,
                                            "factory_code": code})
                for role, n in roles:
                    hire(dept, role, n, code)

        # 제품: 라인마다 5종
        self.line_products: dict[int, list[str]] = {}
        for line in range(1, 11):
            cat, prefix = PRODUCT_CATEGORIES[line]
            codes = []
            for k in range(5):
                pno = (line - 1) * 5 + k + 1
                code = f"P-{pno:03d}"
                t["erp.product"].append({"product_code": code,
                                         "product_name": f"{cat} {prefix}-{pno:03d}",
                                         "category": cat,
                                         "unit_price": rng.randrange(3_000, 60_000, 500)})
                codes.append(code)
            self.line_products[line] = codes

        # 라인, 설비, 자산
        for fcode, _, _, plant, lines in FACTORIES:
            for line in lines:
                line_id = f"L-{line:02d}"
                t["mes.line"].append({"line_id": line_id, "line_name": LINE_NAMES[line],
                                      "plant_code": plant})
                for seq, etype in enumerate(LINE_LAYOUT, 1):
                    eq_id, asset = mes_equipment_id(line, seq), erp_asset_id(line, seq)
                    installed = date(2019 + rng.randrange(0, 6), rng.randrange(1, 13), 1)
                    _, _, model_prefix = EQUIPMENT_TYPES[etype]
                    eq = {"equipment_id": eq_id, "line": line, "line_id": line_id,
                          "type": etype, "factory": fcode, "asset": asset,
                          "model": f"{model_prefix}-{rng.choice(['A', 'B', 'C'])}",
                          "installed_on": installed}
                    self.equipment.append(eq)
                    t["erp.asset"].append({"asset_id": asset, "asset_name": f"{etype} ({eq_id})",
                                           "factory_code": fcode,
                                           "cost_center": f"CC-{fcode}-{line:02d}",
                                           "acquired_on": installed.isoformat(),
                                           "status": "ACTIVE", "remark": ""})

        # 교체 설비: E-305의 ERP 자산이 바뀌었지만 MES는 갱신되지 않았다
        rep = REPLACED_EQUIPMENT
        e305 = self.eq(rep["equipment_id"])
        for a in t["erp.asset"]:
            if a["asset_id"] == rep["old_asset"]:
                a["status"] = "RETIRED"
                a["remark"] = f"{rep['replaced_on']} 설비 교체로 불용 처리. 후속 자산 {rep['new_asset']}"
        t["erp.asset"].append({"asset_id": rep["new_asset"],
                               "asset_name": f"{e305['type']} ({rep['equipment_id']} 교체분)",
                               "factory_code": e305["factory"],
                               "cost_center": f"CC-{e305['factory']}-{e305['line']:02d}",
                               "acquired_on": rep["replaced_on"].isoformat(),
                               "status": "ACTIVE",
                               "remark": f"{rep['equipment_id']} 교체 설비. 구 자산 {rep['old_asset']}"})
        e305["asset"] = rep["new_asset"]          # 이후 CMMS는 새 자산번호로 기록
        e305["installed_on"] = rep["replaced_on"]
        self.anomaly("stale_identifier", "MES 설비 E-305의 erp_asset_no가 교체 전 자산번호로 남아 있음",
                     {"table": "mes.equipment", "equipment_id": "E-305",
                      "mes_value": rep["old_asset"], "correct_value": rep["new_asset"]})

        # MES 설비 테이블: 일부 설비는 ERP 자산번호가 비어 있다
        missing_xref = set(rng.sample([e["equipment_id"] for e in self.equipment
                                       if e["equipment_id"] not in PLANTED.values()], 5))
        for e in self.equipment:
            erp_no = "" if e["equipment_id"] in missing_xref else erp_asset_id(e["line"], int(e["equipment_id"][-2:]))
            t["mes.equipment"].append({"equipment_id": e["equipment_id"], "line_id": e["line_id"],
                                       "equipment_type": e["type"], "model": e["model"],
                                       "erp_asset_no": erp_no,
                                       "installed_on": e["installed_on"].isoformat()})
        for eq_id in sorted(missing_xref):
            self.anomaly("missing_identifier", f"MES 설비 {eq_id}의 erp_asset_no 누락",
                         {"table": "mes.equipment", "equipment_id": eq_id,
                          "correct_value": self.eq(eq_id)["asset"]})

        # 품질 코드, 부품, 설비-부품 관계 (일부 관계는 DB에 없고 매뉴얼에만 있다)
        t["qms.defect_code"] = [{"defect_code": c, "defect_name": n} for c, n in DEFECT_CODES]
        t["cmms.component"] = [{"part_no": p, "part_name": n, "spec": s} for p, n, s in COMPONENTS]
        dropped = set(rng.sample([e["equipment_id"] for e in self.equipment], 5))
        for e in self.equipment:
            parts = TYPE_COMPONENTS[e["type"]]
            drop = rng.choice(parts) if e["equipment_id"] in dropped else None
            assets = [e["asset"]] + ([REPLACED_EQUIPMENT["old_asset"]] if e["equipment_id"] == "E-305" else [])
            for asset in assets:
                for p in parts:
                    if p != drop:
                        t["cmms.equipment_component"].append({"asset_id": asset, "part_no": p})
            if drop:
                self.anomaly("missing_relationship",
                             f"{e['equipment_id']}의 부품 {drop} 관계가 CMMS에 없고 설비 매뉴얼에만 있음",
                             {"table": "cmms.equipment_component", "asset_id": e["asset"],
                              "part_no": drop, "source": f"manuals/{e['type']}.md"})

    def eq(self, eq_id: str) -> dict:
        return next(e for e in self.equipment if e["equipment_id"] == eq_id)

    def anomaly(self, kind: str, description: str, detail: dict):
        self.anomalies.append({"id": f"A-{len(self.anomalies) + 1:03d}", "type": kind,
                               "description": description, "detail": detail})

    # ---------- 이력 데이터 ----------
    def simulate(self):
        rng, t = self.rng, self.tables
        days = (PERIOD_END - PERIOD_START).days + 1
        rate = FULL_PRODUCTION_EVENTS * self.scale / (days * len(self.equipment))
        last_pm = {e["equipment_id"]: PERIOD_START - timedelta(days=rng.randrange(5, 85))
                   for e in self.equipment}
        last_maint = dict(last_pm)
        next_pm_gap = {k: rng.randrange(60, 101) for k in last_pm}
        counters = defaultdict(int)
        planted_seq = defaultdict(int)

        def nid(prefix, width=6):
            counters[prefix] += 1
            return f"{prefix}-{counters[prefix]:0{width}d}"

        for d in range(days):
            day = PERIOD_START + timedelta(days=d)
            in_target = (day.year, day.month) == TARGET_MONTH
            for e in self.equipment:
                eq_id = e["equipment_id"]
                # --- 정비 ---
                self._maybe_maintain(e, day, last_pm, last_maint, next_pm_gap, nid)
                # --- 생산 ---
                n = int(rate) + (1 if rng.random() < rate - int(rate) else 0)
                for _ in range(n):
                    base, _, _ = EQUIPMENT_TYPES[e["type"]]
                    aging = 1 + (day - last_maint[eq_id]).days / 120
                    p_unit = base * aging
                    qty = rng.randrange(200, 801, 10)
                    start = datetime.combine(day, datetime.min.time()) + timedelta(
                        hours=rng.randrange(6, 30), minutes=rng.randrange(0, 60))
                    if start.date() > PERIOD_END:
                        start -= timedelta(hours=8)
                    end = start + timedelta(minutes=qty // 2 + rng.randrange(0, 30))
                    shift = "A" if 6 <= start.hour < 14 else ("B" if 14 <= start.hour < 22 else "C")
                    reported_rate = p_unit * rng.uniform(0.6, 1.0)
                    if in_target and eq_id == PLANTED["self_reported_worst"]:
                        reported_rate = rng.uniform(0.22, 0.28)   # 현장 집계 방식 차이
                    event_id, lot = nid("PE"), nid("LOT")
                    t["mes.production_event"].append({
                        "event_id": event_id, "lot_no": lot, "equipment_id": eq_id,
                        "product_code": rng.choice(self.line_products[e["line"]]),
                        "shift": shift, "started_at": start.isoformat(sep=" "),
                        "ended_at": end.isoformat(sep=" "), "qty_produced": qty,
                        "qty_defect_reported": round(qty * reported_rate)})
                    # --- 검사 (생산 lot의 약 45%를 표본 검사) ---
                    if rng.random() < 0.45:
                        self._inspect(e, lot, start, min(0.95, p_unit * 3), in_target,
                                      planted_seq, nid)

    def _maybe_maintain(self, e, day, last_pm, last_maint, next_pm_gap, nid):
        rng, eq_id = self.rng, e["equipment_id"]
        if eq_id == "E-305" and day > E305_LAST_PM:
            return                                   # 마지막 예방정비 이후 정비 없음 (주기 초과 상황)
        since = (day - last_pm[eq_id]).days
        pm_due = since >= next_pm_gap[eq_id] or (eq_id == "E-305" and day == E305_LAST_PM)
        cm = rng.random() < 0.0115 * (1 + (day - last_maint[eq_id]).days / 90)
        if not (pm_due or cm):
            return
        order_type = "PM" if pm_due else "CM"
        line_stopped = order_type == "CM" and rng.random() < 0.3
        cost = (rng.randrange(300_000, 2_500_001, 10_000) if order_type == "PM"
                else rng.randrange(500_000, 8_000_001, 10_000))
        req_at = datetime.combine(day, datetime.min.time()) + timedelta(hours=rng.randrange(8, 18))
        downtime = rng.randrange(60, 480) if order_type == "PM" else rng.randrange(30, 1440)
        done_at = req_at + timedelta(minutes=downtime + rng.randrange(60, 600))
        threshold = APPROVAL_THRESHOLD_V2 if day >= APPROVAL_V2_FROM else APPROVAL_THRESHOLD_V1
        fac = e["factory"]
        approver = approved_at = ""
        note = ""
        if cost >= threshold:
            approver = self.staff[(fac, "PLANT_MANAGER")][0]
            if line_stopped:
                approved_at = (done_at + timedelta(hours=rng.randrange(2, 30))).isoformat(sep=" ")
                note = "라인 정지 긴급 정비, 사후 승인"
            else:
                approved_at = (req_at + timedelta(minutes=rng.randrange(10, 120))).isoformat(sep=" ")
        oid = nid("MO", 5)
        asset = e["asset"]
        if eq_id == REPLACED_EQUIPMENT["equipment_id"] and day < REPLACED_EQUIPMENT["replaced_on"]:
            asset = REPLACED_EQUIPMENT["old_asset"]       # 교체 전 정비는 구 자산번호로 기록
        self.tables["cmms.maintenance_order"].append({
            "order_id": oid, "asset_id": asset, "order_type": order_type,
            "line_stopped": line_stopped,
            "requested_by": self.rng.choice(self.staff[(fac, "ENGINEER")]),
            "requested_at": req_at.isoformat(sep=" "), "completed_at": done_at.isoformat(sep=" "),
            "downtime_min": downtime, "cost_krw": cost, "approved_by": approver,
            "approved_at": approved_at, "status": "COMPLETED", "note": note})
        last_maint[eq_id] = day
        if order_type == "PM":
            last_pm[eq_id] = day
            next_pm_gap[eq_id] = rng.randrange(60, 101)

    def _inspect(self, e, lot, produced_at, p_lot_fail, in_target, planted_seq, nid):
        rng, t, eq_id = self.rng, self.tables, e["equipment_id"]
        fac = e["factory"]
        at = produced_at + timedelta(hours=rng.randrange(2, 20))
        reinspections, reinspect_fail = (1 if rng.random() < 0.5 else 0), 0.3
        if in_target and eq_id == PLANTED["official_worst"]:
            planted_seq[eq_id] += 1
            fail = planted_seq[eq_id] % 3 != 0            # 2/3 불합격
            reinspections = 0                               # 반복 불합격으로 재검사 없이 보류
        elif in_target and eq_id == PLANTED["reinspection_inflated"]:
            planted_seq[eq_id] += 1
            fail = planted_seq[eq_id] % 2 == 1             # 1/2 불합격
            reinspections, reinspect_fail = 3, 1.0          # 불합격 lot마다 재검사 3회, 모두 불합격
        else:
            fail = rng.random() < p_lot_fail
        valid = not (rng.random() < 0.02 and eq_id not in PLANTED.values())
        first = self._inspection_row(lot, at, fac, fail, False, "", valid, nid)
        if not fail:
            return
        self._defects(first, e, nid)
        prev = first
        for _ in range(reinspections):
            at += timedelta(days=rng.randrange(1, 3))
            again = rng.random() < reinspect_fail
            prev = self._inspection_row(lot, at, fac, again, True, prev, True, nid)
            if again:
                self._defects(prev, e, nid)
            else:
                break

    def _inspection_row(self, lot, at, fac, fail, is_re, original, valid, nid):
        iid = nid("QI", 6)
        self.tables["qms.inspection"].append({
            "inspection_id": iid, "lot_no": lot, "inspected_at": at.isoformat(sep=" "),
            "inspector_id": self.rng.choice(self.staff[(fac, "INSPECTOR")]),
            "sample_qty": self.rng.choice([5, 8, 13, 20]), "result": "FAIL" if fail else "PASS",
            "is_reinspection": is_re, "original_inspection_id": original,
            "is_valid": valid, "invalid_reason": "" if valid else "측정기 교정 기한 만료"})
        return iid

    def _defects(self, inspection_id, e, nid):
        codes = EQUIPMENT_TYPES[e["type"]][1]
        for code in self.rng.sample(codes, k=self.rng.randint(1, len(codes))):
            self.tables["qms.defect"].append({"defect_id": nid("DF", 6), "inspection_id": inspection_id,
                                              "defect_code": code, "defect_qty": self.rng.randint(1, 4)})

    # ---------- 정책 위반·예외와 열린 요청 ----------
    def plant_policy_cases(self):
        rng, orders = self.rng, self.tables["cmms.maintenance_order"]
        # 승인 누락: 승인 기준을 넘었는데 승인 기록이 없다
        for o in rng.sample([o for o in orders if o["approved_by"] and o["note"] == ""], 3):
            o["approved_by"] = o["approved_at"] = ""
            self.anomaly("approval_missing", f"정비 {o['order_id']}가 승인 기준 이상({o['cost_krw']:,}원)인데 승인 기록 없음",
                         {"table": "cmms.maintenance_order", "order_id": o["order_id"]})
        # 규정 변경 함정: 10월 이후 300만~500만 원 정비는 v2 기준으로 승인 대상
        oct_mid = [o for o in orders if o["requested_at"] >= APPROVAL_V2_FROM.isoformat()
                   and 3_000_000 <= o["cost_krw"] < 5_000_000 and o["note"] == "" and o["approved_by"]]
        if oct_mid:
            o = oct_mid[0]
            o["approved_by"] = o["approved_at"] = ""
            self.anomaly("approval_missing_policy_change",
                         f"정비 {o['order_id']}({o['cost_krw']:,}원)는 v1 기준으로는 승인 불필요, v2 기준(2026-10-01~)으로는 승인 필요",
                         {"table": "cmms.maintenance_order", "order_id": o["order_id"]})
        # 정비 요청 (열린 요청 포함)
        reqs = self.tables["cmms.maintenance_request"]
        e207 = self.eq(PLANTED["self_reported_worst"])
        reqs.append({"request_id": "RQ-0001", "asset_id": e207["asset"],
                     "requested_by": self.staff[(e207["factory"], "ENGINEER")][0],
                     "requested_at": "2026-11-25 09:30:00", "reason": "현장 불량 집계 증가에 따른 점검 요청",
                     "estimated_cost_krw": 1_200_000, "status": "OPEN"})
        for i, e in enumerate(rng.sample([e for e in self.equipment
                                          if e["equipment_id"] not in PLANTED.values()], 6), 2):
            reqs.append({"request_id": f"RQ-{i:04d}", "asset_id": e["asset"],
                         "requested_by": self.staff[(e["factory"], "ENGINEER")][0],
                         "requested_at": f"2026-11-{rng.randrange(1, 29):02d} 10:00:00",
                         "reason": rng.choice(["이상 소음 점검", "예방정비 주기 도래", "센서 오작동 점검"]),
                         "estimated_cost_krw": rng.randrange(300_000, 4_000_001, 10_000),
                         "status": rng.choice(["OPEN", "APPROVED", "DONE", "DONE"])})
        self.anomaly("duplicate_request_trap", "E-207에 이미 열린 정비 요청(RQ-0001)이 있어 새 요청은 중복",
                     {"table": "cmms.maintenance_request", "request_id": "RQ-0001",
                      "equipment_id": "E-207"})


# ---------- 지표 계산 (검증과 정답 생성에 사용) ----------
def month_of(ts: str) -> tuple[int, int]:
    return int(ts[:4]), int(ts[5:7])


def defect_rates(tables, month, definition):
    """설비별 불량률. definition: quality_v2(공식), quality_v1(구 기준), production(생산부)."""
    lot_eq = {r["lot_no"]: r["equipment_id"] for r in tables["mes.production_event"]}
    if definition == "production":
        made, bad = defaultdict(int), defaultdict(int)
        for r in tables["mes.production_event"]:
            if month_of(r["started_at"]) == month:
                made[r["equipment_id"]] += r["qty_produced"]
                bad[r["equipment_id"]] += r["qty_defect_reported"]
        return {k: (bad[k] / made[k], made[k]) for k in made}
    total, fail = defaultdict(int), defaultdict(int)
    for r in tables["qms.inspection"]:
        if month_of(r["inspected_at"]) != month:
            continue
        if definition == "quality_v2" and (r["is_reinspection"] or not r["is_valid"]):
            continue
        k = lot_eq[r["lot_no"]]
        total[k] += 1
        fail[k] += r["result"] == "FAIL"
    return {k: (fail[k] / total[k], total[k]) for k in total
            if total[k] >= MIN_INSPECTIONS_FOR_RANKING}


def ranking(rates, n=5):
    return [{"equipment_id": k, "rate": round(v[0], 4), "base": v[1]}
            for k, v in sorted(rates.items(), key=lambda kv: (-kv[1][0], kv[0]))[:n]]


def factory_rates(tables, equipment, month):
    """공장별 공식 불량률(v2)."""
    lot_eq = {r["lot_no"]: r["equipment_id"] for r in tables["mes.production_event"]}
    fac = {e["equipment_id"]: e["factory"] for e in equipment}
    total, fail = defaultdict(int), defaultdict(int)
    for r in tables["qms.inspection"]:
        if month_of(r["inspected_at"]) != month or r["is_reinspection"] or not r["is_valid"]:
            continue
        f = fac[lot_eq[r["lot_no"]]]
        total[f] += 1
        fail[f] += r["result"] == "FAIL"
    return {f: {"rate": round(fail[f] / total[f], 4), "fail": fail[f], "inspections": total[f]}
            for f in sorted(total)}


def verify_and_ground_truth(b: Builder) -> dict:
    t = b.tables
    r2 = ranking(defect_rates(t, TARGET_MONTH, "quality_v2"))
    r1 = ranking(defect_rates(t, TARGET_MONTH, "quality_v1"))
    rp = ranking(defect_rates(t, TARGET_MONTH, "production"))
    def clear_winner(r, eq_id):          # 1위가 의도한 설비이고, 2위와 동률이 아니어야 한다
        return r[0]["equipment_id"] == eq_id and r[0]["rate"] > r[1]["rate"]

    checks = {
        "official_worst": clear_winner(r2, PLANTED["official_worst"]),
        "reinspection_inflated": clear_winner(r1, PLANTED["reinspection_inflated"]),
        "self_reported_worst": clear_winner(rp, PLANTED["self_reported_worst"]),
    }
    if not all(checks.values()):
        raise SystemExit(f"의도한 순위가 만들어지지 않았습니다: {checks}\nv2={r2}\nv1={r1}\nprod={rp}")

    e101 = b.eq("E-101")
    parts = {r["part_no"] for r in t["cmms.equipment_component"] if r["asset_id"] == e101["asset"]}
    asset_to_eq = {e["asset"]: e["equipment_id"] for e in b.equipment}
    sharing = defaultdict(set)
    for r in t["cmms.equipment_component"]:
        eq = asset_to_eq.get(r["asset_id"])
        if eq and eq != "E-101" and r["part_no"] in parts:
            sharing[eq].add(r["part_no"])
    # 서보모터(SM-200)를 쓰는 설비: DB 기준과 매뉴얼까지 반영한 실제 기준
    sm200_db = sorted(asset_to_eq[r["asset_id"]] for r in t["cmms.equipment_component"]
                      if r["part_no"] == "SM-200" and r["asset_id"] in asset_to_eq)
    sm200_true = sorted(e["equipment_id"] for e in b.equipment if "SM-200" in TYPE_COMPONENTS[e["type"]])
    e305_orders = [o for o in t["cmms.maintenance_order"] if o["asset_id"] in
                   (REPLACED_EQUIPMENT["new_asset"], REPLACED_EQUIPMENT["old_asset"])]
    last = max(o["completed_at"] for o in e305_orders if o["order_type"] == "PM")
    month_str = f"{TARGET_MONTH[0]}-{TARGET_MONTH[1]:02d}"
    return {
        "as_of": AS_OF.isoformat(sep=" "), "target_month": month_str,
        "worst_equipment": {"quality_v2_official": r2, "quality_v1_legacy": r1,
                            "production_self_reported": rp},
        "factory_official_defect_rate": factory_rates(t, b.equipment, TARGET_MONTH),
        "e101_components": sorted(parts),
        "equipment_sharing_components_with_e101": {k: sorted(v) for k, v in sorted(sharing.items())},
        "sm200_users": {"db_only": sm200_db, "true": sm200_true,
                        "missing_in_db": sorted(set(sm200_true) - set(sm200_db))},
        "e305": {"current_asset_id": REPLACED_EQUIPMENT["new_asset"],
                 "last_pm_completed_at": last,
                 "days_since_last_pm_as_of": (AS_OF.date() - date.fromisoformat(last[:10])).days,
                 "pm_interval_days": PM_INTERVAL_DAYS},
        "open_requests": [r for r in t["cmms.maintenance_request"] if r["status"] == "OPEN"],
    }


# ---------- 출력 ----------
def write_outputs(b: Builder, out: Path, truth: dict):
    if out.exists():
        shutil.rmtree(out)
    (out / "csv").mkdir(parents=True)
    hashes = {}
    for name in sorted(b.tables):
        rows = b.tables[name]
        path = out / "csv" / f"{name}.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        hashes[name] = {"rows": len(rows), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:16]}
    doc_count = documents.write_all(b, out / "documents", defect_rates, factory_rates, ranking)
    shutil.copy(BASE_DIR / "business_rules" / "rules.yaml", out / "business_rules.yaml")
    dump = lambda obj, p: p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str),
                                       encoding="utf-8")
    dump(b.anomalies, out / "anomalies.json")
    dump(truth, out / "ground_truth.json")
    dump({"dataset_version": DATASET_VERSION, "seed": b.seed, "scale": b.scale,
          "period": [PERIOD_START.isoformat(), PERIOD_END.isoformat()],
          "as_of": AS_OF.isoformat(sep=" "), "documents": doc_count,
          "anomalies": len(b.anomalies), "tables": hashes}, out / "manifest.json")
    return hashes, doc_count


def main():
    ap = argparse.ArgumentParser(description="AI Manufacturing Corp. 데이터셋 생성")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--scale", type=float, default=0.1, help="이력 데이터 규모 (1.0 = 최종 목표)")
    ap.add_argument("--out", type=Path, default=BASE_DIR / "generated")
    args = ap.parse_args()

    b = Builder(args.seed, args.scale)
    b.build_master()
    b.simulate()
    b.plant_policy_cases()
    truth = verify_and_ground_truth(b)
    hashes, docs = write_outputs(b, args.out, truth)

    print(f"{DATASET_VERSION}  seed={args.seed}  scale={args.scale}  as_of={AS_OF}")
    for name, h in hashes.items():
        print(f"  {name:<28} {h['rows']:>7,}행  sha256:{h['sha256']}")
    print(f"  documents: {docs}개 / anomalies: {len(b.anomalies)}개")
    wv = truth["worst_equipment"]
    print(f"  {truth['target_month']} 불량률 1위 — 공식 v2: {wv['quality_v2_official'][0]['equipment_id']}, "
          f"구 기준 v1: {wv['quality_v1_legacy'][0]['equipment_id']}, "
          f"생산부 자체 집계: {wv['production_self_reported'][0]['equipment_id']}")


if __name__ == "__main__":
    main()
