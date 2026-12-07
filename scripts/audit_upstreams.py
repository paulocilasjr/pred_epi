"""Read-only public-source audit; never submits sequences or executes upstream code.

Usage: python scripts/audit_upstreams.py --gh PATH [--output locks/upstream-audit.json]
GitHub CLI is used for all GitHub requests. Public endpoints use the explicit
anonymous authorization scheme so no stored credential is required or exposed.
"""
from __future__ import annotations
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess

REPOSITORIES = {
    "bepipred3": "UberClifford/BepiPred-3.0",
    "epidope": "rnajena/EpiDope",
    "sema": "AIRI-Institute/SEMAi",
    "discotope3": "Magnushhoie/DiscoTope-3.0",
    "scannet": "jertubiana/ScanNet",
    "graphbepi": "biomed-AI/GraphBepi",
}
FILES = {
    "bepipred3": ["README.md", "LICENSE", "requirements.txt", "bepipred3_CLI.py", "bp3/bepipred3.py", "pip/Version12_7/BP3/LICENSE"],
    "epidope": ["README.md", "LICENSE", "Dockerfile", "setup.py", "epidope/cli.py", "epidope/epidope2.py"],
    "sema": ["README.md", "LICENSE", "setup.sh", "epitopes_prediction/README.md"],
    "discotope3": ["README.md", "LICENSE", "requirements.txt", "discotope3/main.py"],
    "scannet": ["README.md", "LICENSE", "predict_bindingsites.py", "requirements.txt"],
    "graphbepi": ["README.md", "LICENSE", "test.py", "requirements.txt"],
}
PAGES = {
    "bepipred2": "https://services.healthtech.dtu.dk/services/BepiPred-2.0/",
    "iedb_sequence": "https://tools.iedb.org/bcell/download/",
    "iedb_nextgen": "https://nextgen-tools.iedb.org/download-all",
    "iedb_sequence_docs": "https://nextgen-tools.iedb.org/docs/tools/bcell_sequence/",
    "ellipro": "https://tools.iedb.org/ellipro/download/",
    "abcpred": "https://webs.iiitd.edu.in/raghava/gpsr/Standalone_softwares.htm",
    "bcepred": "https://webs.iiitd.edu.in/raghava/bcepred/",
    "ibce_el": "http://thegleelab.org/iBCE-EL/",
    "discotope2": "https://services.healthtech.dtu.dk/software.php",
    "seppa3": "https://doi.org/10.1093/nar/gkz413",
    "jameson_wolf": "https://www.dnastar.com/software/lasergene/protean-3d/",
}


def run(command: list[str], env: dict | None = None) -> dict:
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=90)
        return {"exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"exit_code": -1, "stdout": "", "stderr": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gh", required=True)
    parser.add_argument("--output", default="locks/upstream-audit.json")
    parser.add_argument("--skip-pages", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Reuse existing pins and captured responses; fetch only missing evidence")
    args = parser.parse_args()
    env = dict(os.environ, GH_TOKEN="anonymous-public-api")
    def github(endpoint: str) -> dict:
        return run([args.gh, "api", "-H", "Authorization: anonymous", endpoint], env)
    audit = {"schema_version": 1, "audited_at": dt.datetime.now(dt.timezone.utc).isoformat(), "repositories": {}, "pages": {}}
    if args.resume and Path(args.output).exists():
        audit = json.loads(Path(args.output).read_text(encoding="utf-8"))
    for method, repository in REPOSITORIES.items():
        record = audit["repositories"].get(method)
        if record is None:
            record = {"repository": repository, "commit_request": github(f"repos/{repository}/commits/HEAD"), "files": {}}
        commit_request = record["commit_request"]
        if commit_request["exit_code"] == 0:
            commit = json.loads(commit_request["stdout"])["sha"]
            record["revision"] = commit
            tree_result = record.get("tree_request") or github(f"repos/{repository}/git/trees/{commit}?recursive=1")
            record["tree_request"] = tree_result
            tree = json.loads(tree_result["stdout"]).get("tree", []) if tree_result["exit_code"] == 0 else []
            paths = {entry["path"]: entry for entry in tree}
            for requested in FILES[method]:
                actual = next((path for path in paths if path.lower() == requested.lower()), requested)
                if actual in record["files"]:
                    continue
                result = github(f"repos/{repository}/contents/{actual}?ref={commit}")
                if result["exit_code"] == 0:
                    metadata = json.loads(result["stdout"])
                    content = base64.b64decode(metadata.get("content", ""))
                    record["files"][actual] = {"url": f"https://github.com/{repository}/blob/{commit}/{actual}", "sha256": hashlib.sha256(content).hexdigest(), "text": content.decode("utf-8", errors="replace")}
                else:
                    record["files"][actual] = {"error": result}
        audit["repositories"][method] = record
        print(f"Audited {method}: {record.get('revision', 'unresolved')}", flush=True)
    if not args.skip_pages:
        for method, url in PAGES.items():
            # URLs are internal constants, never supplied by an upload.
            script = "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[System.Text.Encoding]::UTF8; try { $r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 60 '" + url + "'; @{status=[int]$r.StatusCode; final_url=$r.BaseResponse.ResponseUri.AbsoluteUri; text=$r.Content} | ConvertTo-Json -Compress -Depth 3 } catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
            result = run(["powershell", "-NoProfile", "-Command", script])
            audit["pages"][method] = {"url": url, "request": result}
            print(f"Audited page {method}: exit {result['exit_code']}", flush=True)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(audit, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Saved {destination}")

if __name__ == "__main__":
    main()
