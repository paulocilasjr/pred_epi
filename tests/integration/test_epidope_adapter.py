"""Synthetic parser/protocol verification ONLY; never predictor readiness evidence."""
import ast
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.schemas import Target, TargetResult
from workers.epidope.adapter import INTERVAL_HEADER, REVISION, SCORE_HEADER, THRESHOLD, normalize, read_outputs
from workers.epidope import invoke


def fixture(directory, scores, regions, sequence=None, alias="target_0"):
    directory.mkdir(exist_ok=True)
    (directory / "epidope").mkdir(exist_ok=True)
    sequence = sequence or "A" * len(scores)
    rows = ["\t".join(SCORE_HEADER)] + [f"{position}\t{aa}\t{score}" for position, (aa, score)
                                               in enumerate(zip(sequence, scores), 1)]
    (directory / "epidope" / (alias + ".csv")).write_text("\n".join(rows) + "\n")
    rows = ["\t".join(INTERVAL_HEADER)]
    for start, end in regions:
        rows.append(f"{alias}\t{start}\t{end}\t{sequence[start-1:end]}\t{sum(scores[start-1:end])/(end-start+1)}")
    # Upstream native file has no final newline, including the no-region case.
    (directory / "predicted_epitopes.csv").write_text("\n".join(rows))
    return {alias: sequence}


def target(sequence, segments=None):
    return Target.model_validate_json(json.dumps({"target_id": "t1", "job_id": "j1",
        "original_record_id": "user header / never a filename", "sequence": sequence,
        "coordinate_basis": "fasta", "residue_map": [
            {"target_id": "t1", "canonical_pos": position, "amino_acid": aa, "observed": False,
             "segment_id": segments[position - 1] if segments else 0}
            for position, aa in enumerate(sequence, 1)]}))


def test_exact_threshold_preserves_native_vs_mask_distinction(tmp_path):
    sequences = fixture(tmp_path, [THRESHOLD] * 9, [(1, 9)])
    data = read_outputs(tmp_path, sequences)
    assert data["native_operator"] == ">=" and data["residue_operator"] == ">"
    assert data["targets"]["target_0"]["residue_mask"] == [False] * 9
    result = normalize(tmp_path, [target("A" * 9)], {"target_0": "t1"})[0]
    TargetResult.model_validate_json(json.dumps(result))
    assert result["candidates"][0]["source"] == "native_interval"
    assert result["candidates"][0]["canonical_residue_ids"] == list(range(1, 10))
    assert all(not call["positive"] for call in result["residue_calls"])


@pytest.mark.parametrize("scores,regions", [
    ([0.9] * 8, []), ([0.9] * 9, [(1, 9)]), ([0.9] * 10, [(1, 10)]),
    ([0.1] * 10, []), ([0.9] * 9 + [0.1] + [0.9] * 9, [(1, 9), (11, 19)]),
    ([0.1] + [0.9] * 9 + [0.1], [(2, 10)]),
    ([0.9] * 9 + [0.1] + [0.9], [(1, 9)]),
])
def test_native_minimum_terminal_and_multiple_regions(tmp_path, scores, regions):
    sequences = fixture(tmp_path, scores, regions)
    data = read_outputs(tmp_path, sequences)["targets"]["target_0"]
    assert [(item["start"], item["end"]) for item in data["native_intervals"]] == regions
    result = normalize(tmp_path, [target(sequences["target_0"])], {"target_0": "t1"})[0]
    assert result["status"] == "succeeded"
    assert len(result["candidates"]) == len(regions)


@pytest.mark.parametrize("score", ["nan", "inf", "-inf", "-0.1", "1.1", "bad"])
def test_rejects_invalid_scores(tmp_path, score):
    sequences = fixture(tmp_path, [0.1] * 9, [])
    path = tmp_path / "epidope/target_0.csv"
    path.write_text(path.read_text().replace("1\tA\t0.1", "1\tA\t" + score))
    with pytest.raises(ValueError):
        read_outputs(tmp_path, sequences)


@pytest.mark.parametrize("mutation", ["truncate", "duplicate", "aminoacid", "comma", "extra_column", "zero"])
def test_rejects_bad_residue_rows(tmp_path, mutation):
    sequences = fixture(tmp_path, [0.9] * 9, [(1, 9)])
    path = tmp_path / "epidope/target_0.csv"
    text = path.read_text()
    if mutation == "truncate":
        text = "\n".join(text.splitlines()[:-1])
    elif mutation == "duplicate":
        text = text.replace("2\tA", "1\tA")
    elif mutation == "aminoacid":
        text = text.replace("2\tA", "2\tC")
    elif mutation == "comma":
        text = text.replace("\t", ",")
    elif mutation == "extra_column":
        text = text.replace("2\tA", "2\tA\textra")
    else:
        text = text.replace("1\tA", "0\tA")
    path.write_text(text)
    with pytest.raises(ValueError):
        read_outputs(tmp_path, sequences)


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "short", "sequence", "mean", "target", "bounds"])
def test_rejects_bad_native_rows(tmp_path, mutation):
    sequences = fixture(tmp_path, [0.9] * 9, [(1, 9)])
    path = tmp_path / "predicted_epitopes.csv"
    rows = path.read_text().splitlines()
    row = rows[1].split("\t")
    if mutation == "missing":
        rows = rows[:1]
    elif mutation == "duplicate":
        rows.append(rows[1])
    else:
        if mutation == "short": row[2] = "8"
        elif mutation == "sequence": row[3] = "C" * 9
        elif mutation == "mean": row[4] = "0.82"
        elif mutation == "target": row[0] = "unknown"
        elif mutation == "bounds": row[2] = "99"
        rows[1] = "\t".join(row)
    path.write_text("\n".join(rows))
    with pytest.raises(ValueError):
        read_outputs(tmp_path, sequences)


def test_aliases_and_native_segments_fail_closed(tmp_path):
    fixture(tmp_path, [0.9] * 9, [(1, 9)])
    with pytest.raises(ValueError, match="safe"):
        read_outputs(tmp_path, {"../escape": "A" * 9})
    with pytest.raises(ValueError, match="one-to-one"):
        normalize(tmp_path, [target("A" * 9)], {"target_0": "t1", "target_1": "t1"})
    with pytest.raises(ValueError, match="segment"):
        normalize(tmp_path, [target("A" * 9, [0] * 4 + [1] * 5)], {"target_0": "t1"})


def test_multiple_targets_are_not_merged(tmp_path):
    fixture(tmp_path, [0.9] * 9, [(1, 9)])
    (tmp_path / "epidope/target_1.csv").write_text("\t".join(SCORE_HEADER) + "\n1\tC\t0.1\n")
    data = read_outputs(tmp_path, {"target_0": "A" * 9, "target_1": "C"})
    assert data["targets"]["target_1"]["native_intervals"] == []
    assert len(data["targets"]["target_0"]["native_intervals"]) == 1


def test_runtime_rejects_modern_python():
    if sys.version_info[:2] != (3, 6):
        with pytest.raises(RuntimeError, match="isolated Python 3.6"):
            invoke.verify_runtime()


def prepare_attempt(tmp_path):
    (tmp_path / "coordinate-map.json").write_text(json.dumps({
        "targets": [{"target_id": "t1", "sequence": "A" * 9}], "aliases": {"target_0": "t1"}}))
    (tmp_path / "input.fasta").write_text(">target_0\n" + "A" * 9 + "\n")


def test_sidecar_only_after_successful_fixed_local_command(tmp_path, monkeypatch):
    prepare_attempt(tmp_path)
    monkeypatch.setattr(invoke, "verify_runtime", lambda: {"synthetic_test": "not_inference"})
    def fake_command(command, check, cwd):
        assert command == ["epidope", "-i", str(tmp_path / "input.fasta"), "-o", str(tmp_path / "raw"),
                           "-t", "0.818", "-p", "1"]
        assert check and cwd == str(tmp_path)
        assert not (tmp_path / "epidope-output.json").exists()
        fixture(tmp_path / "raw", [THRESHOLD] * 9, [(1, 9)])
    monkeypatch.setattr(invoke.subprocess, "run", fake_command)
    result = invoke.run(tmp_path)
    assert result == json.loads((tmp_path / "epidope-output.json").read_text())
    assert result["source_revision"] == REVISION


def test_failed_command_never_publishes_sidecar(tmp_path, monkeypatch):
    prepare_attempt(tmp_path)
    monkeypatch.setattr(invoke, "verify_runtime", lambda: {})
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(7, args[0])
    monkeypatch.setattr(invoke.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        invoke.run(tmp_path)
    assert not (tmp_path / "epidope-output.json").exists()


def test_invoke_rejects_fasta_map_disagreement_before_execution(tmp_path, monkeypatch):
    prepare_attempt(tmp_path)
    (tmp_path / "input.fasta").write_text(">injected\nCCCCCCCCC\n")
    monkeypatch.setattr(invoke, "verify_runtime", lambda: {})
    with pytest.raises(ValueError, match="immutable"):
        invoke.run(tmp_path)
    assert not (tmp_path / "raw").exists()


def test_python36_grammar_and_no_ml_imports():
    for name in ("adapter.py", "invoke.py"):
        ast.parse((ROOT / "workers/epidope" / name).read_text(), feature_version=(3, 6))
    assert "tensorflow" not in sys.modules and "allennlp" not in sys.modules


@pytest.mark.parametrize("scores", [[THRESHOLD] * 9, [0.9] * 8, [0.9] * 9 + [0.1] + [0.9] * 10])
def test_against_pinned_upstream_output_writer(tmp_path, scores):
    # Execute only the authentic serialization function on synthetic scores. This
    # proves format/interval parity, NOT the unavailable trained predictor runtime.
    source = ROOT / "vendor/epidope" / REVISION / "epidope/epidope2.py"
    if not source.exists():
        pytest.skip("Pinned optional upstream source not acquired")
    import hashlib
    assert hashlib.sha256(source.read_bytes()).hexdigest() == invoke.SOURCE_HASHES["epidope2.py"]
    tree = ast.parse(source.read_text())
    writer = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "output_results")
    namespace = {"os": __import__("os"), "np": SimpleNamespace(mean=lambda values: sum(values) / len(values))}
    exec(compile(ast.Module(body=[writer], type_ignores=[]), str(source), "exec"), namespace)
    upstream = namespace["output_results"](str(tmp_path), {
        "target_0": SimpleNamespace(score=scores, sequence="A" * len(scores))}, THRESHOLD, 15, 5)
    parsed = read_outputs(tmp_path, {"target_0": "A" * len(scores)})
    assert [(entry["start"], entry["end"]) for entry in parsed["targets"]["target_0"]["native_intervals"]] == [
        (entry[0], entry[1]) for entry in upstream["target_0"]]


def _wrap(candidates, calls, length):
    from app.schemas import ToolResult, validate_tool_result
    result = ToolResult.model_validate_json(json.dumps({
        "job_id": "j1", "method_id": "epidope", "status": "succeeded", "parameter_snapshot": {},
        "elapsed_seconds": 0, "image_digest": None, "model_versions": {},
        "raw_files": [{"path": "raw/predicted_epitopes.csv", "sha256": "0" * 64, "size_bytes": 1}],
        "target_results": [{"target_id": "t1", "status": "succeeded", "residue_calls": calls, "candidates": candidates}]}))
    return validate_tool_result(result, [target("A" * length)], expected_job_id="j1", expected_method_id="epidope")


def test_boundary_native_interval_passes_shared_validation_but_off_boundary_does_not(tmp_path):
    sequences = fixture(tmp_path, [THRESHOLD] * 9, [(1, 9)])
    result = normalize(tmp_path, [target("A" * 9)], {"target_0": "t1"})[0]
    assert result["candidates"][0]["native_boundary_score"] == THRESHOLD
    _wrap(result["candidates"], result["residue_calls"], 9)          # exact-threshold residues are negative
    tampered = [dict(call, raw_score=0.5) if call["canonical_pos"] == 3 else call for call in result["residue_calls"]]
    with pytest.raises(ValueError, match="contradicts"):
        _wrap(result["candidates"], tampered, 9)


def test_user_selected_operator_and_threshold(tmp_path):
    sequences = fixture(tmp_path, [0.7] * 9, [(1, 9)])
    greater = normalize(tmp_path, [target("A" * 9)], {"target_0": "t1"}, threshold=0.7)[0]
    assert all(not call["positive"] for call in greater["residue_calls"])
    equal = normalize(tmp_path, [target("A" * 9)], {"target_0": "t1"}, threshold=0.7, residue_operator=">=")[0]
    assert all(call["positive"] for call in equal["residue_calls"])
    assert {call["threshold_config_id"] for call in equal["residue_calls"]} == {"epidope-residue-ge-0.7"}
    _wrap(equal["candidates"], equal["residue_calls"], 9)
    with pytest.raises(ValueError, match="operator"):
        read_outputs(tmp_path, sequences, 0.7, "<")
    with pytest.raises(ValueError, match="probability"):
        read_outputs(tmp_path, sequences, 1.5)
