"""가상 기업 AI Manufacturing Corp.의 고정 마스터 데이터와 생성 파라미터.

마스터 데이터(공장, 라인, 설비, 제품, 부품)는 규모와 무관하게 고정이고,
이력 데이터(생산, 검사, 정비)만 --scale 로 크기를 조절한다.
"""
from datetime import date, datetime

DATASET_VERSION = "manufacturing-v0.1"
DEFAULT_SEED = 20261130
PERIOD_START = date(2026, 6, 1)
PERIOD_END = date(2026, 11, 30)          # 데이터 마지막 날 (포함)
AS_OF = datetime(2026, 11, 30, 23, 59, 59)

# 최종 목표 규모 (scale=1.0). 기본 실습은 scale=0.1
FULL_PRODUCTION_EVENTS = 100_000

# 공장: (ERP 공장 코드, 이름, 지역, MES 공장 코드, 라인 번호들)
FACTORIES = [
    ("F100", "평택공장", "경기", "PT", [1, 2, 3, 4]),
    ("F200", "구미공장", "경북", "GM", [5, 6, 7]),
    ("F300", "창원공장", "경남", "CW", [8, 9, 10]),
]

LINE_NAMES = {
    1: "브래킷 가공 1라인", 2: "브래킷 가공 2라인", 3: "하우징 용접라인", 4: "도장 마감라인",
    5: "커버 사출 1라인", 6: "커버 사출 2라인", 7: "모듈 조립라인",
    8: "샤프트 가공라인", 9: "프레임 용접라인", 10: "최종 조립라인",
}

# 설비 유형: (기본 단위 불량률, 대표 불량 코드, 모델명 접두)
EQUIPMENT_TYPES = {
    "CNC가공기": (0.030, ["D01", "D02"], "CNC-5X"),
    "프레스": (0.025, ["D01", "D02"], "PRS-200T"),
    "사출성형기": (0.035, ["D02", "D06"], "INJ-350"),
    "용접로봇": (0.030, ["D04", "D01"], "WLD-R6"),
    "도장설비": (0.040, ["D05", "D02"], "PNT-AUTO"),
    "조립로봇": (0.020, ["D03"], "ASM-R4"),
    "비전검사기": (0.010, ["D03"], "VIS-8K"),
    "컨베이어": (0.005, ["D02"], "CNV-STD"),
}

# 각 라인의 설비 순번(1~10)별 유형. E-{라인}{순번:02} 이므로 E-101은 1라인 1번 CNC가공기
LINE_LAYOUT = ["CNC가공기", "CNC가공기", "프레스", "사출성형기", "용접로봇",
               "도장설비", "조립로봇", "조립로봇", "비전검사기", "컨베이어"]

DEFECT_CODES = [
    ("D01", "치수불량"), ("D02", "외관불량"), ("D03", "기능불량"),
    ("D04", "용접불량"), ("D05", "도장불량"), ("D06", "이물질"),
]

# 부품: (부품번호, 이름, 규격). 공용 부품을 여러 설비 유형이 함께 쓴다
COMPONENTS = [
    ("SM-200", "서보모터", "2.0kW AC 서보"),
    ("BR-6205", "베어링", "6205ZZ 깊은 홈 볼베어링"),
    ("SP-12K", "스핀들", "12,000rpm 주축"),
    ("TL-HLD", "툴홀더", "BT40"),
    ("HY-PMP", "유압펌프", "35MPa 가변용량"),
    ("DIE-SET", "금형세트", "프레스용 순차 금형"),
    ("SCR-40", "사출 스크류", "직경 40mm"),
    ("HTR-BND", "밴드히터", "2.5kW"),
    ("TRC-WLD", "용접 토치", "MIG 500A"),
    ("WFD-4R", "와이어 피더", "4롤 구동"),
    ("NZL-PT", "도장 노즐", "정전 도장용 1.2mm"),
    ("FLT-AIR", "에어필터", "0.01um 코어레스"),
    ("GRP-2F", "그리퍼", "2지 전동 그리퍼"),
    ("RDC-50", "감속기", "1/50 하모닉"),
    ("CAM-8K", "산업용 카메라", "8K 라인스캔"),
    ("LGT-LED", "검사 조명", "링 타입 LED"),
    ("BLT-CNV", "컨베이어 벨트", "PVC 2mm"),
    ("MTR-IND", "유도 전동기", "0.75kW 3상"),
    ("PLC-CPU", "PLC CPU 모듈", "범용 제어 모듈"),
    ("SNS-PRX", "근접 센서", "M12 유도형"),
]

TYPE_COMPONENTS = {
    "CNC가공기": ["SP-12K", "TL-HLD", "SM-200", "BR-6205", "PLC-CPU"],
    "프레스": ["HY-PMP", "DIE-SET", "BR-6205", "PLC-CPU", "SNS-PRX"],
    "사출성형기": ["SCR-40", "HTR-BND", "HY-PMP", "PLC-CPU"],
    "용접로봇": ["TRC-WLD", "WFD-4R", "SM-200", "RDC-50", "PLC-CPU"],
    "도장설비": ["NZL-PT", "FLT-AIR", "MTR-IND", "PLC-CPU"],
    "조립로봇": ["GRP-2F", "SM-200", "RDC-50", "SNS-PRX", "PLC-CPU"],
    "비전검사기": ["CAM-8K", "LGT-LED", "PLC-CPU"],
    "컨베이어": ["BLT-CNV", "MTR-IND", "BR-6205", "SNS-PRX"],
}

PRODUCT_CATEGORIES = {
    1: ("브래킷", "BRK"), 2: ("브래킷", "BRK"), 3: ("하우징", "HSG"), 4: ("하우징", "HSG"),
    5: ("커버", "CVR"), 6: ("커버", "CVR"), 7: ("모듈", "MDL"),
    8: ("샤프트", "SFT"), 9: ("프레임", "FRM"), 10: ("모듈", "MDL"),
}

# 정책 변경 시점
QUALITY_METRIC_V2_FROM = date(2026, 9, 1)
APPROVAL_V2_FROM = date(2026, 10, 1)
APPROVAL_THRESHOLD_V1 = 5_000_000
APPROVAL_THRESHOLD_V2 = 3_000_000
PM_INTERVAL_DAYS = 90
MIN_INSPECTIONS_FOR_RANKING = 5

# 의도적으로 심는 상황 (지난달 = 2026-11)
TARGET_MONTH = (2026, 11)
PLANTED = {
    "official_worst": "E-305",       # 품질관리부 공식 불량률(v2) 최악
    "reinspection_inflated": "E-108",  # 재검사를 포함하면(v1) 최악
    "self_reported_worst": "E-207",  # 생산부 자체 집계 기준 최악
}
REPLACED_EQUIPMENT = {"equipment_id": "E-305", "old_asset": "EQ-000305",
                      "new_asset": "EQ-000412", "replaced_on": date(2026, 7, 10)}
E305_LAST_PM = date(2026, 8, 20)


def mes_equipment_id(line: int, seq: int) -> str:
    return f"E-{line}{seq:02d}"


def erp_asset_id(line: int, seq: int) -> str:
    return f"EQ-{line * 100 + seq:06d}"
