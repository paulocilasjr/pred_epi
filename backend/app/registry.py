"""Read-only registry with fail-closed readiness validation."""
import hashlib
import json
from pathlib import Path


def canonical_hash(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def load_registry(path: str | Path | None = None) -> dict:
    path = Path(path) if path else Path(__file__).resolve().parents[2] / "registry/tools.yaml"
    registry = json.loads(path.read_text(encoding="utf-8"))
    if registry.get("schema_version") != 1 or not isinstance(registry.get("tools"), list):
        raise ValueError("Unsupported registry format")
    ids = set()
    for tool in registry["tools"]:
        if tool["id"] in ids:
            raise ValueError("Duplicate registry method")
        ids.add(tool["id"])
        if tool.get("enabled"):
            if tool.get("status") != "ready" or not tool.get("last_smoke_test") or not has_decision_policy(tool):
                raise ValueError("Enabled method lacks verified readiness evidence")
            if tool.get("license_status") not in {"approved", "verified"}:
                raise ValueError("Enabled method has unresolved licensing")
            if not tool.get("revision") or not tool.get("image_digest"):
                raise ValueError("Enabled method lacks immutable source/image pins")
    return registry


def has_decision_policy(tool: dict) -> bool:
    """A verified source rule, or an explicit user-selected policy with declared parameters."""
    if tool.get("threshold_rule"):
        return True
    return tool.get("threshold_policy") == "user_selected" and bool(tool.get("parameter_definitions"))


def parameters_for(tool: dict, supplied: dict) -> dict:
    """Merge user choices over registry defaults. Decisions the science leaves open are
    declared as parameters (optionally ``required``) so each experiment states them."""
    defaults = tool.get("default_parameters", {})
    definitions = tool.get("parameter_definitions", {})
    if set(supplied) - set(definitions):
        raise ValueError("Only explicitly declared tool parameters may be overridden")
    values = dict(defaults)
    for name, value in supplied.items():
        definition = definitions[name]
        expected = {"integer": int, "number": (int, float), "string": str, "boolean": bool}.get(definition.get("type"))
        if expected is None or not isinstance(value, expected) or (isinstance(value, bool) and definition.get("type") != "boolean"):
            raise ValueError(f"Parameter {name} has the wrong type")
        if "enum" in definition and value not in definition["enum"]:
            raise ValueError(f"Parameter {name} is not an allowed value")
        if "minimum" in definition and value < definition["minimum"] or "maximum" in definition and value > definition["maximum"]:
            raise ValueError(f"Parameter {name} is out of range")
        values[name] = value
    missing = sorted(name for name, definition in definitions.items()
                     if definition.get("required") and values.get(name) is None)
    if missing:
        raise ValueError(f"{tool['id']} requires you to choose: {', '.join(missing)}")
    canonical_hash(values)
    return values
