"""Stateless comparison of results supplied by the user."""
import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..import_formats import FORMATS, parse_native
from ..mapped_import import MAX_TOTAL_MEMBERS, parse_mapped
from ..normalization import MAX_UPLOAD_BYTES
from ..registry import load_registry


MAX_ROWS = 10_000
COORDINATES = ("target", "coordinate_basis", "model", "chain", "start",
               "start_insertion", "end", "end_insertion", "kind")


def format_catalog(tools):
    formats = []
    for tool in tools:
        spec = FORMATS.get(tool["id"])
        formats.append({
            "id": tool["id"], "label": tool["display_name"], "native": spec is not None,
            "requires_target": bool(spec and spec.get("requires_target")),
            "accept": spec["accept"] if spec else ".csv,.tsv,.txt",
            "hint": spec["hint"] if spec else (
                "CSV or TSV with a target and positions or a residue set. Map your column names below. "
                "Include a called column or identify a table of reported candidates."
            ),
        })
    return formats


def check_sequence_agreement(observations):
    """Check shared letters without allocating an array up to the largest position."""
    spans = []
    for row in observations:
        if row["coordinate_basis"] != "sequence" or not row["sequence"]:
            continue
        target = (row["target"], row["model"], row["chain"])
        source = (row["method_id"], row["source_row"])
        if row["kind"] == "discontinuous":
            spans.extend((target, int(member), int(member), letter, source)
                         for member, letter in zip(row["members"], row["sequence"], strict=True))
        else:
            spans.append((target, row["start"], row["end"], row["sequence"], source))
    previous_target, left, right, letters = None, 0, 0, ""
    for target, start, end, sequence, source in sorted(spans):
        if target == previous_target and start <= right:
            overlap = min(end, right) - start + 1
            if sequence[:overlap] != letters[start - left:start - left + overlap]:
                raise ValueError(f"{source[0]}, row {source[1]}: sequence differs at overlapping "
                                 "positions. Check target identifiers and numbering.")
            if end <= right:
                continue
        previous_target, left, right, letters = target, start, end, sequence


def compare_files(uploads, mappings, targets, versions):
    files, observations = [], []
    groups, sequences, calls = {}, {}, {}
    member_count = 0
    for method, filename, data in uploads:
        try:
            text = data.decode("utf-8-sig")
            native = method in FORMATS and method not in mappings
            if native:
                rows = parse_native(method, text, target_id=targets.get(method))
            else:
                rows = parse_mapped(text, mappings.get(method), target_id=targets.get(method))
        except UnicodeDecodeError:
            raise ValueError(f"{method}: supply a UTF-8 text file") from None
        except ValueError as exc:
            raise ValueError(f"{method}: {exc}") from exc
        if len(observations) + len(rows) > MAX_ROWS:
            raise ValueError(f"A report supports up to {MAX_ROWS:,} source rows across all files")
        member_count += sum(len(row.get("members", ())) for row in rows)
        if member_count > MAX_TOTAL_MEMBERS:
            raise ValueError(f"A report supports up to {MAX_TOTAL_MEMBERS:,} explicit set members")
        files.append({"method_id": method, "filename": filename, "sha256": hashlib.sha256(data).hexdigest(),
                      "rows": len(rows), "format": "native" if native else "mapped",
                      "mapping": mappings.get(method, {}), "target_id": targets.get(method), "version": versions.get(method)})
        for number, row in enumerate(rows, 2):
            observation = {"source_row": number, **row, "method_id": method}
            observations.append(observation)
            key = tuple(row[field] for field in COORDINATES) + (tuple(row.get("members", ())),)
            if row["sequence"]:
                previous = sequences.setdefault(key, row["sequence"])
                if previous != row["sequence"]:
                    raise ValueError(f"{method}, row {observation['source_row']}: sequence differs at "
                                     "the same target and coordinates. Check identifiers and numbering.")
            flag = row["called"]
            if flag is not None and calls.setdefault((method, key), flag) != flag:
                raise ValueError(f"{method}, row {observation['source_row']}: contradictory calls at identical coordinates")
            if flag is not True:
                continue
            if key not in groups:
                groups[key] = {field: row[field] for field in COORDINATES}
                if "members" in row:
                    groups[key]["members"] = row["members"]
                groups[key].update(methods=set(), evidence=[])
            group = groups[key]
            group["methods"].add(method)
            group["evidence"].append({field: observation[field] for field in
                                      ("method_id", "source_row", "score", "score_name", "extra_scores")
                                      if field in observation})
    check_sequence_agreement(observations)
    candidates = [{**groups[key], "sequence": sequences.get(key, ""),
                   "methods": sorted(groups[key]["methods"])} for key in sorted(groups)]
    notes = [
        "Each method counts once per exact candidate. Agreement describes the supplied files only.",
        "Score-only records stay in observations. Positions are compared within their reported coordinate system.",
    ]
    if len({file["sha256"] for file in files}) != len(files):
        notes.append("Identical file contents were attributed to multiple tools. Check the source files before interpreting agreement.")
    return {"schema_version": 1, "files": files, "candidates": candidates, "observations": observations, "notes": notes}


def import_router(settings, identity):
    router = APIRouter(prefix="/api/v1/result-imports", dependencies=[Depends(identity)])

    @router.get("/formats")
    def formats():
        return {"formats": format_catalog(load_registry(settings.registry_path)["tools"])}

    @router.post("")
    async def compare(request: Request):
        if request.headers.get("content-type", "").partition(";")[0].lower() != "multipart/form-data":
            raise HTTPException(415, "Upload output files using multipart/form-data")
        known = {t["id"] for t in load_registry(settings.registry_path)["tools"]}
        uploads, selected, metadata = [], set(), {}
        total = 0
        async with request.form(max_files=len(known), max_fields=3, max_part_size=32768) as form:
            for field, item in form.multi_items():
                if field in {"mappings", "targets", "versions"} and isinstance(item, str):
                    if field in metadata:
                        raise HTTPException(422, f"Duplicate {field} field")
                    try:
                        values = json.loads(item)
                    except (ValueError, RecursionError):
                        raise HTTPException(422, f"Invalid {field} JSON") from None
                    if not isinstance(values, dict):
                        raise HTTPException(422, f"{field} must be an object keyed by tool")
                    metadata[field] = values
                    continue
                if field not in known or field in selected or not isinstance(item, UploadFile):
                    raise HTTPException(422, "Supply one output file per selected tool")
                filename = (item.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                if not filename.strip() or len(filename) > 255 or not filename.isprintable():
                    raise HTTPException(422, f"{field}: invalid filename")
                data = await item.read(MAX_UPLOAD_BYTES - total + 1)
                total += len(data)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Maximum combined file size is 10 MiB")
                selected.add(field)
                uploads.append((field, filename, data))
        if not selected:
            raise HTTPException(422, "Select at least one tool and supply its output file")
        if any(set(values) - selected for values in metadata.values()):
            raise HTTPException(422, "File metadata must belong to the selected tools")
        mappings = metadata.get("mappings", {})
        if any(
            not isinstance(mapping, dict) or not all(isinstance(value, str) for value in mapping.values())
            for mapping in mappings.values()
        ):
            raise HTTPException(422, "Column mappings must belong to selected tabular outputs")
        targets, versions = metadata.get("targets", {}), metadata.get("versions", {})
        for values, limit in ((targets, 512), (versions, 100)):
            if any(not isinstance(v, str) or not v or v != v.strip() or not v.isprintable() or len(v) > limit
                   for v in values.values()):
                raise HTTPException(422, "Invalid source target identifier or tool version")
        try:
            return await run_in_threadpool(compare_files, uploads, mappings, targets, versions)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    return router
