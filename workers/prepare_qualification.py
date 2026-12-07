"""Prepare a real upstream fixture request and source/model lock after image build."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.schemas import Target
from workers.common import sha256, atomic_json
from workers.bepipred3.adapter import REVISION
from workers.prepare_sources import verify


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="pred-epi-bepipred3:qualification")
    parser.add_argument("--request", required=True, type=Path)
    args = parser.parse_args()
    acquisition = verify("bepipred3", ROOT / "vendor")
    source = ROOT / "vendor/bepipred3" / REVISION
    assets = ROOT / "vendor/bepipred3/models"
    model_record = json.loads((assets / "acquisition.json").read_text())
    models = {}
    files = {"/opt/predictor/" + name: value for name, value in acquisition["files"].items()}
    for name, value in acquisition["files"].items():
        if name.startswith("bp3/BP3Models/BP3C50IDFFNN/") and name.endswith(".pt"):
            models["/opt/predictor/" + name] = value
    for name, record in model_record["assets"].items():
        if sha256(assets / name) != record["sha256"]:
            raise ValueError("Acquired ESM2 checkpoint integrity failure")
        files["/models/" + name] = record["sha256"]
        models["/models/" + name] = record["sha256"]
    image_id = json.loads(subprocess.run(["docker", "image", "inspect", args.image],
                                        capture_output=True, text=True, check=True).stdout)[0]["Id"]
    license_review = json.loads((ROOT / "workers/bepipred3/qualification-license-review.json").read_text())
    runtime = {"method_id": "bepipred3", "revision": REVISION, "image_digest": image_id,
               "model_hashes": models, "files": files, "licenses": license_review["licenses"],
               "scope": license_review["scope"]}
    runtime_path = assets / "runtime.json"
    if runtime_path.exists():
        previous = json.loads(runtime_path.read_text(encoding="utf-8"))
        archive = assets / ("runtime-" + previous["image_digest"].split(":")[-1] + ".json")
        if archive.exists():
            raise FileExistsError("Previous runtime already archived; do not overwrite qualification history")
        runtime_path.rename(archive)
    atomic_json(runtime_path, runtime)
    fixture = source / "example_antigens/example_antigens.fasta"
    sequence, header = "", None
    for line in fixture.read_text().splitlines():
        if line.startswith(">"):
            if header is not None:
                break
            header = line[1:]
        else:
            sequence += line.strip()
    target = {"target_id": "upstream_fixture_1", "job_id": "offline_smoke", "original_record_id": header,
              "sequence": sequence, "coordinate_basis": "fasta",
              "residue_map": [{"target_id": "upstream_fixture_1", "canonical_pos": index, "amino_acid": aa,
                               "observed": False, "segment_id": 0} for index, aa in enumerate(sequence, 1)]}
    Target.model_validate_json(json.dumps(target))
    request = {"job_id": "offline_smoke", "attempt_id": "qualification_1", "method_id": "bepipred3",
               "targets": [target], "image_digest": image_id, "model_versions": models,
               "parameter_snapshot": {"prediction_mode": "vt_pred", "threshold": 0.1512, "smooth": False}}
    atomic_json(args.request, request)
    print(json.dumps({"image": image_id, "fixture": str(fixture), "residues": len(sequence), "request": str(args.request)}))


if __name__ == "__main__":
    main()
