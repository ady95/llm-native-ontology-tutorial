"""설비 ID(E-xxx)나 ERP 자산번호(EQ-xxxxxx)를 현재 자산번호·과거 자산번호·공장 코드로 해석한다.

    python resolve.py E-305 EQ-000207
    python resolve.py --line L-10
"""
from __future__ import annotations

import re
import sys

from common.database.db import connect

PLANTS = {"PT": ("F100", "평택공장"), "GM": ("F200", "구미공장"), "CW": ("F300", "창원공장")}


def equipment_of_asset(cur, asset_id: str) -> str | None:
    cur.execute("SELECT asset_name FROM erp.asset WHERE asset_id = %s", (asset_id,))
    row = cur.fetchone()
    m = re.search(r"\((E-\d+)", row[0]) if row else None
    return m.group(1) if m else None


def describe(cur, equipment_id: str) -> str:
    cur.execute("""SELECT e.equipment_type, e.line_id, l.plant_code, e.erp_asset_no
                   FROM mes.equipment e JOIN mes.line l USING (line_id) WHERE e.equipment_id = %s""",
                (equipment_id,))
    row = cur.fetchone()
    if not row:
        return f"{equipment_id}: MES에 없는 설비입니다"
    etype, line, plant, mes_asset = row
    erp_code, factory = PLANTS[plant]
    # ERP 자산명에 '(E-305)' 또는 '(E-305 교체분)'처럼 설비 ID가 들어 있다
    cur.execute("""SELECT asset_id, status, acquired_on, COALESCE(remark, '') FROM erp.asset
                   WHERE asset_name ~ %s ORDER BY acquired_on""", (rf"\({equipment_id}[ )]",))
    assets = cur.fetchall()
    current = [a for a in assets if a[1] == "ACTIVE"]
    past = [a for a in assets if a[1] != "ACTIVE"]
    lines = [f"{equipment_id} ({etype}, 라인 {line}, MES 공장 {plant} = ERP {erp_code} {factory})"]
    for a in current:
        lines.append(f"  현재 자산번호: {a[0]} (ACTIVE, 취득 {a[2]}) {a[3]}".rstrip())
    for a in past:
        lines.append(f"  과거 자산번호: {a[0]} ({a[1]}, 취득 {a[2]}) {a[3]}".rstrip())
    if not current:
        lines.append("  현재 자산번호: 없음 (ERP에 ACTIVE 자산이 없습니다)")
    if current and mes_asset != current[-1][0]:
        lines.append(f"  주의: MES erp_asset_no 값({mes_asset or '비어 있음'})이 현재 자산번호와 다릅니다. "
                     "이력 조회는 현재·과거 자산번호를 모두 쓰세요.")
    return "\n".join(lines)


def main(args: list[str]) -> None:
    if not args:
        raise SystemExit(__doc__)
    with connect() as conn, conn.cursor() as cur:
        if args[0] == "--line":
            cur.execute("SELECT equipment_id FROM mes.equipment WHERE line_id = %s ORDER BY equipment_id", (args[1],))
            ids = [r[0] for r in cur.fetchall()]
            if not ids:
                raise SystemExit(f"라인 {args[1]}에 설비가 없습니다")
        else:
            ids = []
            for x in (a.strip().upper() for a in args):
                if x.startswith("EQ-"):
                    eq = equipment_of_asset(cur, x)
                    if not eq:
                        print(f"{x}: ERP에 없는 자산번호입니다")
                        continue
                    x = eq
                ids.append(x)
        print("\n".join(describe(cur, i) for i in dict.fromkeys(ids)))


if __name__ == "__main__":
    main(sys.argv[1:])
