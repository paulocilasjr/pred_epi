"""Worker infrastructure tests only: synthetic rows are NEVER readiness evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.schemas import Target, ToolResult
from workers.bepipred3.adapter import HEADER, normalize
from workers.common import atomic_json, supervise
from workers.runner import execute, load_request
from scripts.smoke import container_command


def target(sequence="ACD", segments=None):
    return Target.model_validate_json(json.dumps({"target_id": "t1", "job_id": "job1",
        "original_record_id": "fixture", "sequence": sequence, "coordinate_basis": "fasta",
        "residue_map": [{"target_id": "t1", "canonical_pos": index, "amino_acid": aa,
            "observed": False, "segment_id": (segments or [0] * len(sequence))[index - 1]}
            for index, aa in enumerate(sequence, 1)]}))


def request():
    return {"job_id": "job1", "attempt_id": "attempt1", "method_id": "bepipred3",
            "targets": [target().model_dump(mode="json")], "parameter_snapshot": {},
            "image_digest": None, "model_versions": {}}


def csv_file(tmp_path, rows):
    path = tmp_path / "raw.csv"
    path.write_text(",".join(HEADER) + "\n" + "\n".join(f"target_0,{aa},{score},0.5" for aa, score in rows))
    return path


def test_bp3_exact_threshold_and_segments(tmp_path):
    path = csv_file(tmp_path, [("A", 0.1512), ("C", 0.9), ("D", 0.1)])
    result = normalize(path, [target(segments=[0, 1, 1])], {"target_0": "t1"}, "raw.csv")[0]
    assert [call["positive"] for call in result["residue_calls"]] == [True, True, False]
    assert [candidate["canonical_residue_ids"] for candidate in result["candidates"]] == [[1], [2]]


@pytest.mark.parametrize("rows", [[("A", 0.3)], [("C", 0.3), ("C", 0.3), ("D", 0.3)],
    [("A", "nan"), ("C", 0.3), ("D", 0.3)], [("A", 1.1), ("C", 0.3), ("D", 0.3)]])
def test_bp3_rejects_truncation_mismatch_nonfinite(tmp_path, rows):
    with pytest.raises(ValueError):
        normalize(csv_file(tmp_path, rows), [target()], {"target_0": "t1"}, "raw.csv")


def test_empty_candidates_is_real_success_not_failed(tmp_path):
    result = normalize(csv_file(tmp_path, [(aa, 0.1) for aa in "ACD"]), [target()], {"target_0": "t1"}, "raw.csv")
    assert result[0]["status"] == "succeeded"
    assert result[0]["candidates"] == []
    assert len(result[0]["residue_calls"]) == 3


def test_blocked_registry_produces_explicit_valid_failure(tmp_path):
    output = tmp_path / "result.json"
    result = execute(request(), [target()], output, registry=ROOT / "registry/tools.yaml",
                     runtime_path=tmp_path / "missing.json", qualification=False, timeout=5,
                     cancellation=threading.Event())
    assert result["status"] == "failed"
    assert "blocked" in result["failure_reason"]
    assert result["target_results"] == []
    ToolResult.model_validate_json(output.read_text())


def test_qualification_does_not_bypass_licenses(tmp_path):
    result = execute(request(), [target()], tmp_path / "result.json", registry=ROOT / "registry/tools.yaml",
                     runtime_path=tmp_path / "missing.json", qualification=True, timeout=5,
                     cancellation=threading.Event())
    assert result["status"] == "failed"
    assert "runtime manifest" in result["failure_reason"]


def test_request_rejects_commands_and_traversal(tmp_path):
    for data in ({**request(), "command": ["unsafe"]}, {**request(), "attempt_id": "../escape"}):
        path = tmp_path / "request.json"
        path.write_text(json.dumps(data))
        with pytest.raises(ValueError):
            load_request(path)


def test_atomic_output_refuses_duplicate_completion(tmp_path):
    path = tmp_path / "result.json"
    atomic_json(path, {"first": True})
    with pytest.raises(FileExistsError):
        atomic_json(path, {"first": False})
    assert json.loads(path.read_text()) == {"first": True}


def test_process_failure_preserves_stderr(tmp_path):
    result = supervise([sys.executable, "-c", "import sys; print('actual failure', file=sys.stderr); sys.exit(7)"],
                       tmp_path, timeout=5, cancellation=threading.Event())
    assert result.status == "failed" and result.returncode == 7
    assert "actual failure" in (tmp_path / "stderr.log").read_text()


@pytest.mark.parametrize("cancel", [False, True])
def test_timeout_and_cancellation_kill_process_tree(tmp_path, cancel):
    marker = tmp_path / "escaped-child"
    child = "import time; from pathlib import Path; time.sleep(2); Path(" + repr(str(marker)) + ").write_text('escaped')"
    parent = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c'," + repr(child) + "]); time.sleep(30)"
    event = threading.Event()
    timer = threading.Timer(0.3, event.set)
    if cancel:
        timer.start()
    result = supervise([sys.executable, "-c", parent], tmp_path, timeout=0.5, cancellation=event)
    timer.cancel()
    assert result.status == ("cancelled" if cancel else "timed_out")
    time.sleep(2.1)
    assert not marker.exists(), "child process survived cancellation/timeout"


def test_cli_rejects_existing_attempt_directory(tmp_path):
    data = tmp_path / "request.json"
    data.write_text(json.dumps(request()))
    output = tmp_path / "attempt"
    output.mkdir()
    (output / "existing").write_text("another attempt")
    result = subprocess.run([sys.executable, "-m", "workers.runner", "--request", str(data),
                             "--output", str(output / "result.json")], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode != 0
    assert "must be empty" in result.stderr
    assert not (output / "result.json").exists()


def test_smoke_enforces_offline_minimal_mounts(tmp_path):
    command = container_command("sha256:" + "a" * 64, "smoke", tmp_path / "input", tmp_path / "attempt", tmp_path / "models")
    assert command[command.index("--network") + 1] == "none"
    assert command[command.index("--pull") + 1] == "never"
    assert command[command.index("--user") + 1] == "10001:10001"
    mounts = [command[index + 1] for index, arg in enumerate(command) if arg == "--mount"]
    assert len(mounts) == 3
    assert len([mount for mount in mounts if not mount.endswith("readonly")]) == 1
    assert all("docker.sock" not in mount for mount in mounts)
