import csv
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.schemas import Target  # noqa: E402
from workers.bepipred3.adapter import HEADER, normalize  # noqa: E402


def target():
    return Target.model_validate_json(json.dumps({"target_id": "t1", "original_record_id": "r", "sequence": "AAAA",
        "coordinate_basis": "fasta", "residue_map": [{"target_id": "t1", "canonical_pos": i, "amino_acid": "A",
        "observed": False, "segment_id": 0} for i in range(1, 5)]}))


def raw(tmp_path, scores):
    path = tmp_path / "raw_output.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        for score in scores:
            writer.writerow(["target_0", "A", score, score])
    return path


def test_user_threshold_controls_calls_candidates_and_provenance(tmp_path):
    path = raw(tmp_path, [0.10, 0.20, 0.30, 0.10])
    default = normalize(path, [target()], {"target_0": "t1"}, "raw.csv")[0]
    assert [c["canonical_residue_ids"] for c in default["candidates"]] == [[2, 3]]      # 0.1512 default
    strict = normalize(path, [target()], {"target_0": "t1"}, "raw.csv", threshold=0.25)[0]
    assert [c["canonical_residue_ids"] for c in strict["candidates"]] == [[3]]
    assert {c["threshold_config_id"] for c in strict["residue_calls"]} == {"bepipred3-vt-ge-0.25"}
    assert {c["threshold_config_id"] for c in default["residue_calls"]} == {"bepipred3-vt-ge-0.1512"}


@pytest.mark.parametrize("bad", [-0.1, 1.1, True, "0.2"])
def test_invalid_threshold_rejected(tmp_path, bad):
    with pytest.raises(ValueError, match="probability"):
        normalize(raw(tmp_path, [0.5] * 4), [target()], {"target_0": "t1"}, "raw.csv", threshold=bad)
