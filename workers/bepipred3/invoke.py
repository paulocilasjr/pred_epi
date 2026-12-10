"""Fixed local-only upstream API bridge. Run exclusively inside the predictor image."""
import json
import os
from pathlib import Path
import sys


def main() -> None:
    attempt = Path(os.environ.get("PRED_EPI_ATTEMPT_ROOT", "/attempt"))
    threshold = float(json.loads((attempt / "parameters.json").read_text(encoding="utf-8"))["threshold"])
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be a probability")
    source = Path("/opt/predictor")
    weights = Path("/models/esm2_t33_650M_UR50D.pt")
    regression = weights.with_name("esm2_t33_650M_UR50D-contact-regression.pt")
    if not weights.is_file() or not regression.is_file():
        raise RuntimeError("Both local ESM-2 checkpoints are required; downloading at inference is forbidden")
    sys.path.insert(0, str(source))
    import argparse
    import torch
    # Original ESM-2 uses Namespace metadata. Keep weights-only loading enabled;
    # permit this inert metadata type, never arbitrary checkpoint globals.
    torch.serialization.add_safe_globals([argparse.Namespace])
    from bp3 import bepipred3
    antigens = bepipred3.Antigens(attempt / "input.fasta", attempt / "encodings",
                                add_seq_len=False, run_esm_model_local=str(weights))
    prediction = bepipred3.BP3EnsemblePredict(antigens, rolling_window_size=9, top_pred_pct=0.2)
    prediction.run_bp3_ensemble()
    prediction.create_csvfile(attempt / "raw")
    prediction.bp3_pred_variable_threshold(attempt / "raw", var_threshold=threshold)


if __name__ == "__main__":
    main()
