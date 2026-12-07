"""Bootstrap verification of acquired predictors and explicit readiness blockers.

No network access occurs by default. Public source acquisition is a separate,
explicit operation; this command never accepts licenses on an operator's behalf.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from workers.prepare_sources import METHODS, acquire, verify


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--acquire", action="store_true")
    parser.add_argument("--gh")
    parser.add_argument("--noncommercial-acquisition", action="store_true")
    args = parser.parse_args()
    if args.acquire and not (args.method and args.gh and args.noncommercial_acquisition):
        parser.error("Acquisition needs --method, --gh and --noncommercial-acquisition")
    methods = (args.method,) if args.method else METHODS
    reports = []
    for method in methods:
        try:
            if args.acquire:
                record = acquire(method, args.gh, ROOT / "vendor")
            else:
                record = verify(method, ROOT / "vendor")
            reports.append({"method_id": method, "source_hashes_verified": True,
                "revision": record["revision"], "unresolved_lfs_pointers": len(record["unresolved_lfs_pointers"]),
                "inference_verified": False})
        except (OSError, ValueError, RuntimeError) as error:
            reports.append({"method_id": method, "source_hashes_verified": False, "error": str(error)})
    tools = json.loads((ROOT / "registry/tools.yaml").read_text(encoding="utf-8"))["tools"]
    blocked = [{"method_id": tool["id"], "status": tool["status"], "blockers": tool["blockers"]}
               for tool in tools if tool["status"] != "ready"]
    print(json.dumps({"sources": reports, "blocked_predictors": blocked,
                      "ready_predictors": [tool["id"] for tool in tools if tool["status"] == "ready"]}, indent=2))
    return int(any(not report["source_hashes_verified"] for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
