"""Smart Collection rules: nested AND/OR/NOT over track facts. Evaluated in Python (fine for 10k+ tracks).

Rule JSON: {"op": "and"|"or", "rules": [ {"field": "bpm", "cmp": "between", "value": [124, 126]},
            {"not": {"field": "owned", "cmp": "eq", "value": true}}, {"op": "or", "rules": [...]} ]}
"""

from __future__ import annotations

from typing import Any

FIELDS = {"artist", "title", "version", "label", "year", "bpm", "key", "genre", "plays", "djs", "owned",
          "prepool", "favorite", "reviewed", "status", "set_id", "dj", "first_seen", "last_seen", "tags",
          "has_version", "extended"}
CMPS = {"eq", "ne", "gt", "gte", "lt", "lte", "between", "contains", "in", "exists"}


def validate(rule: dict[str, Any], depth: int = 0) -> None:
    if depth > 8:
        raise ValueError("rule nesting too deep")
    if "not" in rule:
        validate(rule["not"], depth + 1)
        return
    if "op" in rule:
        if rule["op"] not in ("and", "or") or not isinstance(rule.get("rules"), list):
            raise ValueError("op must be and/or with a rules list")
        for r in rule["rules"]:
            validate(r, depth + 1)
        return
    if rule.get("field") not in FIELDS:
        raise ValueError(f"unknown field {rule.get('field')}")
    if rule.get("cmp") not in CMPS:
        raise ValueError(f"unknown comparison {rule.get('cmp')}")


def _cmp(v: Any, cmp: str, target: Any) -> bool:
    if cmp == "exists":
        return (v not in (None, "", [])) == bool(target)
    if isinstance(v, (list, set, tuple)):
        if cmp == "contains":
            return any(str(target).lower() in str(x).lower() for x in v)
        if cmp == "in":
            return any(x in target for x in v)
        if cmp == "eq":
            return target in v
        if cmp == "ne":
            return target not in v
        return False
    if v is None:
        return cmp == "ne"
    if cmp == "eq":
        return v == target if not isinstance(v, str) else v.lower() == str(target).lower()
    if cmp == "ne":
        return v != target if not isinstance(v, str) else v.lower() != str(target).lower()
    if cmp == "contains":
        return str(target).lower() in str(v).lower()
    if cmp == "in":
        return v in target
    try:
        if cmp == "between":
            return target[0] <= v <= target[1]
        return {"gt": v > target, "gte": v >= target, "lt": v < target, "lte": v <= target}[cmp]
    except TypeError:
        return False


def matches(rule: dict[str, Any], facts: dict[str, Any]) -> bool:
    if not rule:
        return True
    if "not" in rule:
        return not matches(rule["not"], facts)
    if "op" in rule:
        rs = rule["rules"]
        return all(matches(r, facts) for r in rs) if rule["op"] == "and" else any(matches(r, facts) for r in rs)
    return _cmp(facts.get(rule["field"]), rule["cmp"], rule.get("value"))
