"""Fixed legacy-only local command and JSON sidecar; Python 3.6 compatible.

This is preparation, not an enabled worker. No model download or modern backend
import is permitted here. The pinned source/model gate precedes prediction.
"""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

try:
    from .adapter import AMINO_ACIDS, REVISION, SAFE_ALIAS, THRESHOLD, read_outputs
except ImportError:
    from adapter import AMINO_ACIDS, REVISION, SAFE_ALIAS, THRESHOLD, read_outputs

SOURCE_HASHES = {
    "epidope2.py": "110d7685458e9d0ebe70bcf7d074d1744de2c4775cef81732068945a571f6713",
    "cli.py": "cd514678c1892223d6fab0b461c89506995257941a182056df87d2e9fb53965f",
    "utils/embedder.py": "89d85db22168b9fa73784da03a6c9f4ac7d6effb344fb8d12325232fdb80e6a0",
    "elmo_settings/options.json": "93c6c9e910e86ee6ca327b1dab256d3f0a7f0fbd848e92d030f07f94f0a2db99",
}
MODEL_HASHES = {
    "elmo_settings/weights.hdf5": "ea8f985ea8869df7dbe3d1d9e6738acf03c3600ef110ef3eac9c8bf96a48bd48",
}
FOLD_HASHES = [
    "fbae9447d280d541ca78074b8b0da5cf6f631f6513d18650deae86e626031183",
    "40451adf8a7eeac59a9717f10bb015d1946c8a241c73899dc1794437d6c83e13",
    "abe4a5c58a94de5ac612ca2081152b6c8a4f383e82ab264809f3bf7ebdfe1daf",
    "c0a540b80926d868490abffe27ae11718b2f2ed61e4a5be30b13f1fde608fae8",
    "87644963fc5aa1edfff431bf5cd783d411312338aeb59d30128face2a8e3ecb1",
    "dce312a9fe2a76d1edca3e3e94213a79e15e131d6a4f43c7c49b8d57f03031c3",
    "37de03fbcc3a58e8cc9d0e9ae99334dde0df5bdbac106fb374b924fced39cf7d",
    "1896c73fc773abc7f5f80faa6ad5738152f74dcf91ca34087d2b9f08cf507f26",
    "2bcf3a9d9a8ea016772be8b0a556840cba1708b60c9b3a87c879311abc46963f",
    "6b5604ae87e664040ae4dde007985f7865a61f144de6241eb5dfa0543d471a0b",
]
for index, checksum in enumerate(FOLD_HASHES, 1):
    MODEL_HASHES["epidope_weights/weights_model_k-fold_run_{}_both_embeddings_50epochs.hdf5".format(index)] = checksum


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_runtime():
    if sys.version_info[:2] != (3, 6):
        raise RuntimeError("EpiDope requires its isolated Python 3.6 runtime")
    import epidope
    source = Path(epidope.__file__).resolve().parent
    for relative, expected in dict(SOURCE_HASHES, **MODEL_HASHES).items():
        path = source / relative
        if (not path.is_file() or any(parent.is_symlink() for parent in (path, *path.parents))
                or sha256(path) != expected):
            raise RuntimeError("Unverified source/model or unresolved LFS pointer: " + relative)
    versions = {}
    for module_name, expected in (("tensorflow", "1.13.1"), ("torch", "0.4.1"),
                                  ("keras", "2.3.1"), ("allennlp", "0.7.2")):
        module = importlib.import_module(module_name)
        actual = module.__version__
        if actual != expected:
            raise RuntimeError("Unverified EpiDope dependency {}: {} != {}".format(module_name, actual, expected))
        versions[module_name] = actual
    return versions


def run(attempt=Path("/attempt")):
    """Caller owns supervision/resource limits; subprocess stays in its process group."""
    versions = verify_runtime()
    coordinate_map = json.loads((attempt / "coordinate-map.json").read_text(encoding="utf-8"))
    targets = coordinate_map["targets"]
    aliases = coordinate_map["aliases"]
    target_map = {target["target_id"]: target for target in targets}
    if len(target_map) != len(targets) or len(aliases) != len(targets) or set(aliases.values()) != set(target_map):
        raise ValueError("Duplicate/missing EpiDope aliases or targets")
    sequences = {alias: target_map[identifier]["sequence"] for alias, identifier in aliases.items()}
    # Validate the exact internally generated FASTA before passing it to upstream.
    if not sequences or any(not SAFE_ALIAS.fullmatch(alias) for alias in sequences):
        raise ValueError("Unsafe EpiDope FASTA alias")
    if any(not sequence or not set(sequence) <= AMINO_ACIDS for sequence in sequences.values()):
        raise ValueError("Unsupported EpiDope FASTA sequence")
    expected_fasta = "".join(">{}\n{}\n".format(alias, sequence) for alias, sequence in sequences.items())
    if (attempt / "input.fasta").read_text(encoding="ascii") != expected_fasta:
        raise ValueError("EpiDope FASTA does not match immutable coordinate map")
    chosen = {}
    if (attempt / "parameters.json").is_file():
        chosen = json.loads((attempt / "parameters.json").read_text(encoding="utf-8"))
    threshold = chosen.get("threshold", THRESHOLD)
    operator = chosen.get("residue_operator", ">")
    raw = attempt / "raw"
    raw.mkdir(exist_ok=False)
    command = ["epidope", "-i", str(attempt / "input.fasta"), "-o", str(raw),
               "-t", str(threshold), "-p", "1"]
    subprocess.run(command, check=True, cwd=str(attempt))
    output = read_outputs(raw, sequences, threshold, operator)
    output["dependency_versions"] = versions
    output["command"] = command
    output["source_revision"] = REVISION
    # Never publish a success sidecar for a failed command or invalid/truncated output.
    with (attempt / "epidope-output.json").open("x", encoding="utf-8") as stream:
        json.dump(output, stream, allow_nan=False, sort_keys=True)
        stream.write("\n")
    return output


if __name__ == "__main__":
    run()
