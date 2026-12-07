"""Bootstrap-only download of official ESM-2 assets with TLS and local hash lock.

The official facebook ESM-2 model card declares MIT. This acquisition does not
clear the BepiPred root academic/noncommercial scope or transitive dependencies.
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import ssl
import urllib.request

from prepare_sources import digest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "esm2_t33_650M_UR50D.pt": "https://dl.fbaipublicfiles.com/fair-esm/models/esm2_t33_650M_UR50D.pt",
    "esm2_t33_650M_UR50D-contact-regression.pt": "https://dl.fbaipublicfiles.com/fair-esm/regression/esm2_t33_650M_UR50D-contact-regression.pt",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args()
    context = ssl.create_default_context(cafile=str(args.ca_bundle) if args.ca_bundle else None)
    destination = ROOT / "vendor/bepipred3/models"
    destination.mkdir(exist_ok=True)
    card_url = "https://huggingface.co/facebook/esm2_t33_650M_UR50D/raw/main/README.md"
    with urllib.request.urlopen(card_url, context=context, timeout=90) as response:
        card = response.read()
    if b"license: mit" not in card.split(b"---", 2)[1]:
        raise RuntimeError("Official ESM-2 model-card license changed; review before acquisition")
    (destination / "model-card.md").write_bytes(card)
    records = {}
    for name, url in ASSETS.items():
        target = destination / name
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite acquired model: {name}")
        partial = target.with_suffix(target.suffix + ".partial")
        with urllib.request.urlopen(url, context=context, timeout=120) as response, partial.open("xb") as output:
            expected_size = int(response.headers["Content-Length"])
            total = 0
            for chunk in iter(lambda: response.read(4 * 1024**2), b""):
                output.write(chunk)
                total += len(chunk)
            if total != expected_size:
                raise RuntimeError(f"Incomplete download: {total}/{expected_size}")
        partial.rename(target)
        records[name] = {"url": url, "sha256": digest(target), "size_bytes": total}
        print(f"Acquired {name}: {total} bytes", flush=True)
    record = {"assets": records, "license_reference": card_url, "license_card_sha256": digest(destination / "model-card.md"),
              "acquired_at": dt.datetime.now(dt.timezone.utc).isoformat(), "inference_verified": False}
    (destination / "acquisition.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
