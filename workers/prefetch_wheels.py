"""Prefetch exact resolved wheels and retain their embedded license notices.

Run only at bootstrap. Metadata alone is not license approval; inspect retained
notices before creating runtime approval records. Never executes wheel code.
"""
import argparse
import hashlib
import json
from pathlib import Path
import ssl
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ca-bundle", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True)
    context = ssl.create_default_context(cafile=str(args.ca_bundle) if args.ca_bundle else None)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    records, requirements = [], []
    for item in report["install"]:
        metadata = item["metadata"]
        name, version = metadata["name"], metadata["version"]
        url = item["download_info"]["url"]
        expected = item["download_info"]["archive_info"]["hashes"]["sha256"]
        filename = urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1])
        if not filename.endswith(".whl") or "/" in filename or "\\" in filename:
            raise ValueError("Only safe binary wheel names accepted")
        wheel = args.output / filename
        if not wheel.exists():
            with urllib.request.urlopen(url, context=context, timeout=120) as response, wheel.open("xb") as stream:
                for chunk in iter(lambda: response.read(4 * 1024**2), b""):
                    stream.write(chunk)
        with wheel.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Wheel hash mismatch: {filename}")
        notices = {}
        with zipfile.ZipFile(wheel) as archive:
            for path in archive.namelist():
                if ".dist-info/" in path and any(part in path.upper() for part in ("LICENSE", "COPYING", "NOTICE")) and not path.endswith("/"):
                    notices[path] = archive.read(path).decode("utf-8", errors="replace")
        record = {"name": name, "version": version, "sha256": actual, "url": url,
                  "metadata_license": metadata.get("license"), "license_expression": metadata.get("license_expression"),
                  "classifiers": [value for value in metadata.get("classifier", []) if value.startswith("License")],
                  "notices": notices, "approval": "pending review"}
        records.append(record)
        requirements.append(f"{name}=={version} --hash=sha256:{actual}")
        print(f"Verified {name} {version}; captured {len(notices)} embedded notices", flush=True)
    (args.output / "license-review.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    (args.output / "requirements.lock").write_text("\n".join(requirements) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
