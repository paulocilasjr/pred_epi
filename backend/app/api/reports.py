"""Thin API adapter over the independently verified consensus engine."""
from ..consensus import (DISCLAIMER, PRIMARY_HEADERS, evidence_document, exact_matches,
                         export_residue_tsv, export_table, primary_rows, shared_coverage)


def groups_for(outputs, targets, view):
    candidates = [candidate for output in outputs if output.status == "succeeded"
                  for target in output.target_results if target.status == "succeeded" for candidate in target.candidates]
    return exact_matches(candidates, targets) if view == "exact" else shared_coverage(candidates, targets)


def build_report(outputs, targets, view="exact", method_families=None):
    groups = groups_for(outputs, targets, view)
    evidence = evidence_document(outputs, targets, method_families=method_families)
    return {"view": view, "columns": list(PRIMARY_HEADERS), "rows": primary_rows(groups, targets),
            "state": evidence["state"], "disclaimer": DISCLAIMER, "evidence": evidence[view],
            "discontinuous_overlaps": evidence["discontinuous_overlaps"]}


def export_report(outputs, targets, view, format):
    return export_table(groups_for(outputs, targets, view), targets, delimiter="," if format == "csv" else "\t")


def export_residues(outputs, targets):
    return export_residue_tsv(outputs, targets)


def page_report(report, offset, limit):
    """Keep expanded evidence aligned with its primary table rows on every page."""
    return {**report, "rows": report["rows"][offset:offset + limit],
            "evidence": report["evidence"][offset:offset + limit],
            "total": len(report["rows"]), "offset": offset, "limit": limit}
