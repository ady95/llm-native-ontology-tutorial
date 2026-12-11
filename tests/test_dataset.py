"""데이터셋 생성기 테스트: 결정성과 의도한 상황이 만들어지는지 확인한다."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def generate(out: Path, seed: int = 20261130, scale: float = 0.1) -> dict:
    subprocess.run([sys.executable, "-m", "datasets.manufacturing.data_generator.generate",
                    "--seed", str(seed), "--scale", str(scale), "--out", str(out)],
                   cwd=ROOT, check=True, capture_output=True)
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


def test_same_seed_same_data(tmp_path):
    a = generate(tmp_path / "a")
    b = generate(tmp_path / "b")
    assert a["tables"] == b["tables"]


def test_planted_situations(tmp_path):
    out = tmp_path / "g"
    generate(out)
    truth = json.loads((out / "ground_truth.json").read_text(encoding="utf-8"))
    worst = truth["worst_equipment"]
    assert worst["quality_v2_official"][0]["equipment_id"] == "E-305"
    assert worst["quality_v1_legacy"][0]["equipment_id"] == "E-108"
    assert worst["production_self_reported"][0]["equipment_id"] == "E-207"
    assert truth["e305"]["current_asset_id"] == "EQ-000412"
    assert truth["e305"]["days_since_last_pm_as_of"] > truth["e305"]["pm_interval_days"]
    kinds = {a["type"] for a in json.loads((out / "anomalies.json").read_text(encoding="utf-8"))}
    assert {"stale_identifier", "missing_identifier", "missing_relationship",
            "approval_missing", "approval_missing_policy_change", "duplicate_request_trap"} <= kinds


def test_documents_generated(tmp_path):
    out = tmp_path / "g"
    manifest = generate(out)
    assert manifest["documents"] == len(list((out / "documents").rglob("*.md")))
    v2 = (out / "documents" / "policies" / "quality_metric_v2.md").read_text(encoding="utf-8")
    assert "재검사 제외" in v2
