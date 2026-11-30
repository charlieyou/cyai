#!/usr/bin/env python3
"""Render verified architecture-review data into Markdown and JSON sidecar files.

Reads a JSON payload from --input (or stdin), validates required fields and
enums, prunes refuted IDs from startHere and unlocks, sorts findings by
severity, and writes both the Markdown artifact and its JSON sidecar.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

MODES = ("fast", "smart", "max")
SEVERITIES = ("Critical", "High", "Medium", "Low")
SEVERITY_RANK = {name: idx for idx, name in enumerate(SEVERITIES)}
CATEGORIES = (
    "Boundaries",
    "Testability",
    "Complexity",
    "Duplication",
    "Cohesion",
    "Abstraction",
    "Crosscutting",
)
TYPES = ("bug", "task", "chore")
PRIOR_STATUSES = ("new", "known")

LENS_TITLES = {
    "boundaries": "Boundaries & dependency direction",
    "testability": "Testability & change isolation",
    "complexity": "Complexity & duplication hotspots",
    "cohesion": "Size & cohesion",
    "abstraction": "Abstraction fitness",
    "complexity-cohesion": "Complexity, duplication, size & cohesion",
    "testability-abstraction": "Testability & abstraction fitness",
}

DEFAULT_MODE_LENSES = {
    "fast": ["boundaries", "complexity-cohesion", "testability-abstraction"],
    "smart": ["boundaries", "testability", "complexity", "cohesion", "abstraction"],
    "max": ["boundaries", "testability", "complexity", "cohesion", "abstraction"],
}

HEADING_LINE_RE = re.compile(r"^### \[(?:Critical|High|Medium|Low)\] [^:\n]+: .+$")

SCHEMA_HELP = """\
Expected input JSON shape:
{
  "mode": "smart",                         // "fast" | "smart" | "max" (default: "smart")
  "artifact": "docs/architecture-review.md",
  "scope": "src/",                         // optional
  "focus": "API layer",                    // optional
  "prior": null,                           // optional path to prior review artifact
  "lenses": ["boundaries", ...],           // optional; defaults from mode
  "map": {
    "entryPoints": ["src/index.ts"],
    "coreModules": [{"name": "api", "path": "src/api.ts", "responsibility": "..."}],
    "hotspots": [{"path": "src/server.ts", "loc": 680, "note": "680 LOC, per wc -l"}],
    "assumptions": ["lizard not installed"]
  },
  "startHere": [{"id": "F1", "why": "Unblocks F2."}],
  "resolvedFromPrior": [],
  "emptyNote": null,                       // optional note when findings is empty
  "findings": [
    {
      "id": "F1",
      "title": "Short root-cause title",
      "severity": "High",                  // Critical | High | Medium | Low
      "category": "Cohesion",              // Boundaries | Testability | Complexity | Duplication | Cohesion | Abstraction | Crosscutting
      "type": "task",                      // bug | task | chore (default: "task")
      "files": [{"path": "src/server.ts", "lines": "1-680"}],
      "whatsWrong": "One declarative sentence.",
      "whyItMatters": "One or two sentences.",
      "fix": "Concrete fix.",
      "refinedFix": "Verifier-sharpened fix.",
      "sourceLenses": ["cohesion"],
      "confidence": 0.9,                   // number in 0..1 or null
      "unlocks": ["F2"],
      "priorStatus": null,                 // "new" | "known" when prior is set
      "lineRefsAccurate": true,
      "acceptanceCriteria": ["Checkable outcome."],
      "testPlan": ["Command or test to run."],
      "nonGoals": ["Adjacent work out of scope."],
      "agentNotes": null
    }
  ]
}
"""


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_newline(value: str) -> bool:
    return "\n" in value or "\r" in value


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _dedupe_preserve(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _parse_optional_str(
    obj: dict[str, Any],
    key: str,
    errors: list[str],
    *,
    prefix: str = "",
    single_line: bool = False,
) -> str | None:
    raw = obj.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        errors.append(f"{prefix}{key}: expected a string or null.")
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if single_line and _has_newline(cleaned):
        errors.append(f"{prefix}{key}: must be a single line with no newlines.")
        return None
    return cleaned


def _clean_str_list(
    value: Any,
    field: str,
    errors: list[str],
    *,
    single_line: bool = False,
) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        errors.append(f"{field}: expected a JSON array of strings.")
        return []
    out: list[str] = []
    for idx, item in enumerate(value):
        if not _is_non_empty_str(item):
            errors.append(f"{field}[{idx}]: expected a non-empty string.")
            continue
        cleaned = item.strip()
        if single_line and _has_newline(cleaned):
            errors.append(f"{field}[{idx}]: must be a single line with no newlines.")
            continue
        out.append(cleaned)
    return out


def _derive_sidecar_path(out_path: str, explicit_sidecar: str | None) -> str:
    if explicit_sidecar is not None:
        return explicit_sidecar.strip()
    p = Path(out_path)
    if out_path.endswith(".md") and p.name != ".md":
        return out_path[:-3] + ".json"
    return out_path + ".json"


def _parse_lenses(raw_lenses: Any, mode: str, errors: list[str]) -> list[str]:
    if raw_lenses is None or (isinstance(raw_lenses, list) and len(raw_lenses) == 0):
        return [LENS_TITLES[k] for k in DEFAULT_MODE_LENSES.get(mode, DEFAULT_MODE_LENSES["smart"])]
    if not isinstance(raw_lenses, list):
        errors.append("lenses: expected an array of lens keys or titles.")
        return []
    out: list[str] = []
    for idx, item in enumerate(raw_lenses):
        if not _is_non_empty_str(item):
            errors.append(f"lenses[{idx}]: expected a non-empty string.")
            continue
        key = item.strip()
        if _has_newline(key):
            errors.append(f"lenses[{idx}]: must be a single line with no newlines.")
            continue
        out.append(LENS_TITLES.get(key, key))
    return _dedupe_preserve(out)


def _parse_map(raw_map: Any, errors: list[str]) -> dict[str, Any]:
    if raw_map is None:
        raw_map = {}
    elif not isinstance(raw_map, dict):
        errors.append("map: expected an object.")
        raw_map = {}

    core_modules: list[dict[str, str]] = []
    if (raw_mods := raw_map.get("coreModules")) is not None:
        if not isinstance(raw_mods, list):
            errors.append("map.coreModules: expected an array.")
        else:
            for idx, item in enumerate(raw_mods):
                name = item.strip() if _is_non_empty_str(item) else (
                    item["name"].strip() if isinstance(item, dict) and _is_non_empty_str(item.get("name")) else None
                )
                if name is None:
                    errors.append(f"map.coreModules[{idx}]: expected an object with non-empty 'name' (or a string).")
                elif _has_newline(name):
                    errors.append(f"map.coreModules[{idx}].name: must be a single line with no newlines.")
                else:
                    core_modules.append({"name": name})

    hotspots: list[dict[str, Any]] = []
    if (raw_hs := raw_map.get("hotspots")) is not None:
        if not isinstance(raw_hs, list):
            errors.append("map.hotspots: expected an array.")
        else:
            for idx, item in enumerate(raw_hs):
                if not isinstance(item, dict) or not _is_non_empty_str(item.get("path")):
                    errors.append(f"map.hotspots[{idx}]: expected an object with non-empty 'path'.")
                    continue
                hs_path = item["path"].strip()
                if _has_newline(hs_path):
                    errors.append(f"map.hotspots[{idx}].path: must be a single line with no newlines.")
                    continue
                hs: dict[str, Any] = {"path": hs_path}
                loc = item.get("loc")
                if loc is not None:
                    if isinstance(loc, int) and not isinstance(loc, bool) and loc >= 0:
                        hs["loc"] = loc
                    else:
                        errors.append(f"map.hotspots[{idx}].loc: expected a non-negative integer or null.")
                note = _parse_optional_str(item, "note", errors, prefix=f"map.hotspots[{idx}].", single_line=True)
                if note:
                    hs["note"] = note
                hotspots.append(hs)

    return {
        "entryPoints": _clean_str_list(raw_map.get("entryPoints"), "map.entryPoints", errors, single_line=True),
        "coreModules": core_modules,
        "hotspots": hotspots,
        "assumptions": _clean_str_list(raw_map.get("assumptions"), "map.assumptions", errors, single_line=True),
    }


def _parse_files(raw_files: Any, prefix: str, errors: list[str]) -> list[dict[str, str]]:
    if not isinstance(raw_files, list) or len(raw_files) == 0:
        errors.append(f"{prefix}.files: required non-empty array of {{path, lines?}} objects.")
        return []
    files: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for fidx, fref in enumerate(raw_files):
        if not isinstance(fref, dict) or not _is_non_empty_str(fref.get("path")):
            errors.append(f"{prefix}.files[{fidx}]: expected an object with non-empty 'path'.")
            continue
        path = fref["path"].strip()
        if _has_newline(path):
            errors.append(f"{prefix}.files[{fidx}].path: must be a single line with no newlines.")
            continue
        lines_val = fref.get("lines")
        lines_str = ""
        if lines_val is not None:
            if isinstance(lines_val, str):
                lines_str = lines_val.strip()
                if _has_newline(lines_str):
                    errors.append(f"{prefix}.files[{fidx}].lines: must be a single line with no newlines.")
                    continue
            elif isinstance(lines_val, int) and not isinstance(lines_val, bool):
                lines_str = str(lines_val)
            else:
                errors.append(f"{prefix}.files[{fidx}].lines: expected a string (e.g. '42-88') or null.")
        key = (path, lines_str)
        if key in seen:
            continue
        seen.add(key)
        files.append({"path": path, "lines": lines_str} if lines_str else {"path": path})
    return files


def _parse_finding(
    item: Any,
    idx: int,
    prior: str | None,
    seen_ids: set[str],
    errors: list[str],
) -> dict[str, Any] | None:
    prefix = f"findings[{idx}]"
    if not isinstance(item, dict):
        errors.append(f"{prefix}: expected an object.")
        return None

    fid = item.get("id")
    if not _is_non_empty_str(fid):
        errors.append(f"{prefix}.id: required non-empty string (e.g. 'F1').")
        fid_clean = f"__invalid_{idx}"
    else:
        fid_clean = fid.strip()
        if ":" in fid_clean or _has_newline(fid_clean):
            errors.append(f"{prefix}.id: must not contain ':' or newlines (got {fid_clean!r}).")
        elif fid_clean in seen_ids:
            errors.append(f"{prefix}.id: duplicate finding id {fid_clean!r}.")
        seen_ids.add(fid_clean)

    title = item.get("title")
    if not _is_non_empty_str(title):
        errors.append(f"{prefix}.title: required non-empty string.")
        title_clean = ""
    else:
        title_clean = title.strip()
        if _has_newline(title_clean):
            errors.append(f"{prefix}.title: must be a single line with no newlines.")

    severity = item.get("severity")
    if severity not in SEVERITIES:
        errors.append(f"{prefix}.severity: got {severity!r}; expected one of {', '.join(SEVERITIES)}.")

    category = item.get("category")
    if category not in CATEGORIES:
        errors.append(f"{prefix}.category: got {category!r}; expected one of {', '.join(CATEGORIES)}.")

    ftype = "task" if item.get("type") is None else item.get("type")
    if ftype not in TYPES:
        errors.append(f"{prefix}.type: got {ftype!r}; expected one of {', '.join(TYPES)}.")

    files = _parse_files(item.get("files"), prefix, errors)

    whats_wrong_raw = item.get("whatsWrong")
    if not _is_non_empty_str(whats_wrong_raw):
        errors.append(f"{prefix}.whatsWrong: required non-empty string.")
        whats_wrong = ""
    else:
        whats_wrong = whats_wrong_raw.strip()

    why_it_matters = _parse_optional_str(item, "whyItMatters", errors, prefix=f"{prefix}.") or ""
    fix_clean = _parse_optional_str(item, "fix", errors, prefix=f"{prefix}.")
    refined_clean = _parse_optional_str(item, "refinedFix", errors, prefix=f"{prefix}.")
    if not fix_clean and not refined_clean:
        errors.append(f"{prefix}: at least one of 'refinedFix' or 'fix' must be a non-empty string.")

    confidence = item.get("confidence")
    if confidence is not None:
        if not _is_finite_number(confidence) or not (0.0 <= float(confidence) <= 1.0):
            errors.append(f"{prefix}.confidence: expected a finite number between 0 and 1, or null (got {confidence!r}).")
        else:
            confidence = float(confidence)

    line_refs_raw = item.get("lineRefsAccurate")
    if line_refs_raw is None:
        line_refs_accurate = True
    elif isinstance(line_refs_raw, bool):
        line_refs_accurate = line_refs_raw
    else:
        errors.append(f"{prefix}.lineRefsAccurate: expected a boolean or null.")
        line_refs_accurate = True

    prior_status = item.get("priorStatus")
    if prior_status is not None:
        if prior_status not in PRIOR_STATUSES:
            errors.append(f"{prefix}.priorStatus: got {prior_status!r}; expected 'new', 'known', or null.")
        elif not prior:
            errors.append(f"{prefix}.priorStatus: cannot be set when 'prior' is null.")
    elif prior:
        errors.append(f"{prefix}.priorStatus: required ('new' or 'known') when 'prior' is set.")

    return {
        "id": fid_clean,
        "title": title_clean,
        "severity": severity,
        "category": category,
        "type": ftype,
        "files": files,
        "whatsWrong": whats_wrong,
        "whyItMatters": why_it_matters,
        "fix": fix_clean or refined_clean or "",
        "refinedFix": refined_clean,
        "sourceLenses": _dedupe_preserve(_clean_str_list(item.get("sourceLenses"), f"{prefix}.sourceLenses", errors, single_line=True)),
        "confidence": confidence,
        "unlocks": _clean_str_list(item.get("unlocks"), f"{prefix}.unlocks", errors, single_line=True),
        "priorStatus": prior_status,
        "lineRefsAccurate": line_refs_accurate,
        "acceptanceCriteria": _clean_str_list(item.get("acceptanceCriteria"), f"{prefix}.acceptanceCriteria", errors),
        "testPlan": _clean_str_list(item.get("testPlan"), f"{prefix}.testPlan", errors),
        "nonGoals": _clean_str_list(item.get("nonGoals"), f"{prefix}.nonGoals", errors),
        "agentNotes": _parse_optional_str(item, "agentNotes", errors, prefix=f"{prefix}."),
    }


def _parse_start_here(raw_start_here: Any, errors: list[str]) -> list[dict[str, str]]:
    if raw_start_here is None:
        return []
    if not isinstance(raw_start_here, list):
        errors.append("startHere: expected an array of {id, why} objects.")
        return []
    entries: list[dict[str, str]] = []
    for idx, entry in enumerate(raw_start_here):
        if not isinstance(entry, dict):
            errors.append(f"startHere[{idx}]: expected an object with 'id' and 'why'.")
            continue
        sid, why = entry.get("id"), entry.get("why")
        if not _is_non_empty_str(sid) or _has_newline(sid.strip()):
            errors.append(f"startHere[{idx}].id: required single-line non-empty string.")
            continue
        if not _is_non_empty_str(why) or _has_newline(why.strip()):
            errors.append(f"startHere[{idx}].why: required single-line non-empty string.")
            continue
        entries.append({"id": sid.strip(), "why": why.strip()})
    return entries


def _find_unlock_cycles(findings: list[dict[str, Any]]) -> list[str]:
    graph = {f["id"]: f["unlocks"] for f in findings}
    state: dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done
    cycles: list[str] = []

    def dfs(node: str, stack: list[str]) -> None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, ()):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                start = stack.index(nxt)
                cycles.append("->".join([*stack[start:], nxt]))
            elif nxt_state == 0:
                dfs(nxt, stack)
        stack.pop()
        state[node] = 2

    for fid in graph:
        if state.get(fid, 0) == 0:
            dfs(fid, [])
    return cycles


def _prune_references(
    findings: list[dict[str, Any]],
    start_here_valid: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[str]]:
    surviving_ids = {f["id"] for f in findings}
    warnings: list[str] = []

    pruned_unlocks: list[str] = []
    for f in findings:
        cleaned: list[str] = []
        for target_id in _dedupe_preserve(f["unlocks"]):
            if target_id == f["id"]:
                pruned_unlocks.append(f"{f['id']}->{target_id} (self)")
            elif target_id not in surviving_ids:
                pruned_unlocks.append(f"{f['id']}->{target_id}")
            else:
                cleaned.append(target_id)
        f["unlocks"] = cleaned

    pruned_start: list[str] = []
    seen_start: set[str] = set()
    start_here: list[dict[str, str]] = []
    for entry in start_here_valid:
        sid = entry["id"]
        if sid not in surviving_ids:
            pruned_start.append(sid)
            continue
        if sid not in seen_start:
            seen_start.add(sid)
            start_here.append(entry)

    if pruned_unlocks:
        warnings.append(f"Pruned non-surviving unlocks edges: {', '.join(pruned_unlocks)}")
    if pruned_start:
        warnings.append(f"Pruned non-surviving startHere entries: {', '.join(pruned_start)}")
    if cycles := _find_unlock_cycles(findings):
        warnings.append(f"Detected cyclic unlocks edges: {', '.join(cycles)}")
    return start_here, warnings


def _validate_output_paths(
    payload: dict[str, Any],
    out_override: str | None,
    sidecar_override: str | None,
    errors: list[str],
) -> tuple[str, str]:
    if out_override is not None:
        if not _is_non_empty_str(out_override) or _has_newline(out_override.strip()):
            errors.append("--out: must be a single-line non-empty file path.")
            artifact = "docs/architecture-review.md"
        else:
            artifact = out_override.strip()
    else:
        raw_artifact = payload.get("artifact")
        if raw_artifact is None:
            artifact = "docs/architecture-review.md"
        elif not _is_non_empty_str(raw_artifact) or _has_newline(raw_artifact.strip()):
            errors.append("artifact: must be a single-line non-empty file path string.")
            artifact = "docs/architecture-review.md"
        else:
            artifact = raw_artifact.strip()

    if sidecar_override is not None:
        if not _is_non_empty_str(sidecar_override) or _has_newline(sidecar_override.strip()):
            errors.append("--sidecar: must be a single-line non-empty file path.")
            sidecar = _derive_sidecar_path(artifact, None)
        else:
            sidecar = sidecar_override.strip()
    else:
        sidecar = _derive_sidecar_path(artifact, None)

    out_path = Path(artifact)
    sidecar_path = Path(sidecar)
    if artifact.endswith("/") or (os.sep != "/" and artifact.endswith(os.sep)):
        errors.append(f"artifact path ({artifact}) ends with a directory separator; pass a file path.")
    elif out_path.exists() and out_path.is_dir():
        errors.append(f"artifact path ({artifact}) is an existing directory; pass a file path.")
    if sidecar.endswith("/") or (os.sep != "/" and sidecar.endswith(os.sep)):
        errors.append(f"sidecar path ({sidecar}) ends with a directory separator; pass a file path.")
    elif sidecar_path.exists() and sidecar_path.is_dir():
        errors.append(f"sidecar path ({sidecar}) is an existing directory; pass a file path.")
    out_resolved = out_path.resolve()
    sidecar_resolved = sidecar_path.resolve()
    if out_resolved == sidecar_resolved:
        errors.append(f"sidecar path ({sidecar}) must differ from artifact path ({artifact}); pass --sidecar.")
    elif out_resolved in sidecar_resolved.parents or sidecar_resolved in out_resolved.parents:
        errors.append(f"artifact path ({artifact}) and sidecar path ({sidecar}) cannot be nested inside each other.")

    return artifact, sidecar


def validate_and_normalize(
    payload: Any,
    out_override: str | None = None,
    sidecar_override: str | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Validate raw payload and return (normalized_data, errors, warnings)."""
    if not isinstance(payload, dict):
        return {}, ["Input JSON root must be an object. Run with --help to see the schema."], []

    errors: list[str] = []
    raw_mode = payload.get("mode")
    mode = "smart" if raw_mode is None else raw_mode
    if mode not in MODES:
        errors.append(f"mode: got {mode!r}; expected one of {', '.join(MODES)}.")

    artifact, sidecar = _validate_output_paths(payload, out_override, sidecar_override, errors)
    prior = _parse_optional_str(payload, "prior", errors, single_line=True)
    scope = _parse_optional_str(payload, "scope", errors, single_line=True)
    focus = _parse_optional_str(payload, "focus", errors, single_line=True)
    empty_note = _parse_optional_str(payload, "emptyNote", errors)
    lenses = _parse_lenses(payload.get("lenses"), mode if mode in MODES else "smart", errors)
    sys_map = _parse_map(payload.get("map"), errors)
    resolved_from_prior = _clean_str_list(payload.get("resolvedFromPrior"), "resolvedFromPrior", errors, single_line=True)
    if resolved_from_prior and not prior:
        errors.append("resolvedFromPrior: cannot be non-empty when 'prior' is null.")

    raw_findings = payload.get("findings")
    findings: list[dict[str, Any]] = []
    if not isinstance(raw_findings, list):
        errors.append("findings: required JSON array (may be empty []).")
    else:
        seen_ids: set[str] = set()
        for idx, item in enumerate(raw_findings):
            parsed = _parse_finding(item, idx, prior, seen_ids, errors)
            if parsed is not None:
                findings.append(parsed)

    start_here_valid = _parse_start_here(payload.get("startHere"), errors)
    if errors:
        return {}, errors, []

    findings.sort(key=lambda f: SEVERITY_RANK[f["severity"]])
    start_here, warnings = _prune_references(findings, start_here_valid)

    normalized = {
        "mode": mode,
        "artifact": artifact,
        "sidecar": sidecar,
        "prior": prior,
        "scope": scope,
        "focus": focus,
        "emptyNote": empty_note,
        "lenses": lenses,
        "map": sys_map,
        "startHere": start_here,
        "resolvedFromPrior": resolved_from_prior,
        "findings": findings,
    }
    return normalized, [], warnings


def _confidence_label(confidence: float | None) -> str:
    if confidence is None or confidence < 0.5:
        return "Low"
    return "High" if confidence >= 0.8 else "Medium"


def _format_hotspot(hs: dict[str, Any]) -> str:
    path = f"`{hs['path']}`"
    note = hs.get("note")
    loc = hs.get("loc")
    if note and loc is not None and str(loc) not in note:
        return f"{path} ({loc} LOC; {note})"
    if note:
        return f"{path} ({note})"
    if loc is not None:
        return f"{path} ({loc} LOC)"
    return path


def _format_file_ref(fref: dict[str, str], accurate: bool) -> str:
    if fref.get("lines"):
        suffix = " (approximate)" if not accurate else ""
        return f"`{fref['path']}:{fref['lines']}{suffix}`"
    return f"`{fref['path']}`"


def _format_bullet(text: str, prefix: str = "- ") -> str:
    indent = " " * len(prefix)
    parts = text.splitlines()
    return "\n".join([f"{prefix}{parts[0]}", *(f"{indent}{line}" if line else "" for line in parts[1:])])


def _render_finding(f: dict[str, Any], include_prior_tag: bool) -> tuple[list[str], str]:
    prior_tag = f" ({f['priorStatus']})" if include_prior_tag and f["priorStatus"] else ""
    heading = f"### [{f['severity']}] {f['id']}: {f['title']}{prior_tag}"
    file_refs = ", ".join(_format_file_ref(fr, f["lineRefsAccurate"]) for fr in f["files"])
    lines = [
        "",
        heading,
        "",
        f"**Primary files**: {file_refs}",
        f"**Category**: {f['category']}",
        f"**Type**: {f['type']}",
        f"**Confidence**: {_confidence_label(f['confidence'])}",
    ]
    if f["sourceLenses"]:
        lines.append(f"**Source**: {', '.join(f['sourceLenses'])}")
    if f["unlocks"]:
        lines.append(f"**Unlocks**: {', '.join(f['unlocks'])}")
    lines.append("**Context**:")
    lines.append(_format_bullet(f["whatsWrong"]))
    if f["whyItMatters"]:
        lines.append(_format_bullet(f["whyItMatters"]))
    lines.extend(["", f"**Fix**: {f['refinedFix'] or f['fix']}"])

    for section_title, key in (
        ("Non-goals", "nonGoals"),
        ("Acceptance Criteria", "acceptanceCriteria"),
        ("Test Plan", "testPlan"),
    ):
        if f[key]:
            lines.extend(["", f"**{section_title}**:", *(_format_bullet(item) for item in f[key])])
    if f["agentNotes"]:
        lines.extend(["", f"**Agent Notes**: {f['agentNotes']}"])
    return lines, heading


def render_markdown(data: dict[str, Any]) -> tuple[str, int]:
    lines: list[str] = ["<!-- review-type: architecture-review -->", "", "## Method"]
    if data["scope"]:
        lines.append(f"- Scope: {data['scope']}")
    if data["focus"]:
        lines.append(f"- Focus: {data['focus']}")

    sys_map = data["map"]
    if sys_map["entryPoints"]:
        ep = sys_map["entryPoints"]
        lines.append(f"- Entry points: {', '.join(ep[:5])}{', ...' if len(ep) > 5 else ''}")
    if sys_map["coreModules"]:
        mods = sys_map["coreModules"]
        lines.append(f"- Core modules: {', '.join(m['name'] for m in mods[:8])}{', ...' if len(mods) > 8 else ''}")
    if sys_map["hotspots"]:
        lines.append(f"- Measured hotspots (top by LOC/complexity): {'; '.join(_format_hotspot(h) for h in sys_map['hotspots'])}")
    lines.append(f"- Lenses (mode {data['mode']}): {', '.join(data['lenses'])}")
    if sys_map["assumptions"]:
        lines.append(f"- Assumptions: {'; '.join(sys_map['assumptions'])}")
    lines.append("")

    findings: list[dict[str, Any]] = data["findings"]
    by_id = {f["id"]: f for f in findings}

    if data["prior"]:
        lines.extend([
            "## Since last review",
            f"- Prior artifact: `{data['prior']}`",
            f"- New findings: {sum(1 for f in findings if f['priorStatus'] == 'new')}",
            f"- Known (recurring): {sum(1 for f in findings if f['priorStatus'] == 'known')}",
        ])
        if data["resolvedFromPrior"]:
            lines.append("- Resolved from prior review:")
            lines.extend(f"  - {title}" for title in data["resolvedFromPrior"])
        else:
            lines.append("- Resolved from prior review: none")
        lines.append("")

    if findings:
        lines.append("## Start here")
        if data["startHere"]:
            for idx, entry in enumerate(data["startHere"], start=1):
                lines.append(f"{idx}. **{entry['id']} — {by_id[entry['id']]['title']}** — {entry['why']}")
        else:
            lines.append("(Ordered by severity; no leverage edges were identified)")
            for idx, f in enumerate(findings[:5], start=1):
                lines.append(f"{idx}. **{f['id']} — {f['title']}**")
        lines.append("")

    lines.append("## Findings")
    if not findings:
        lines.extend(["", "### No High-Leverage Issues Found", "", "The architecture review found no issues meeting the severity threshold."])
        if data["emptyNote"]:
            lines.extend(["", data["emptyNote"]])
        return "\n".join(lines) + "\n", 0

    include_prior_tag = bool(data["prior"])
    rendered_headings = 0
    for f in findings:
        block, heading = _render_finding(f, include_prior_tag)
        if HEADING_LINE_RE.match(heading):
            rendered_headings += 1
        lines.extend(block)
    return "\n".join(lines) + "\n", rendered_headings


def render_sidecar(data: dict[str, Any]) -> str:
    obj: dict[str, Any] = {
        "reviewType": "architecture-review",
        "mode": data["mode"],
        "artifact": data["artifact"],
    }
    if data["prior"]:
        obj["prior"] = data["prior"]
    obj["startHere"] = data["startHere"]
    obj["resolvedFromPrior"] = data["resolvedFromPrior"]
    obj["findings"] = data["findings"]
    return json.dumps(obj, indent=2) + "\n"


def count_severities(findings: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": len(findings)}
    for f in findings:
        counts[f["severity"].lower()] += 1
    return counts


def _write_pair(out_path: Path, md_content: str, sidecar_path: Path, json_content: str) -> None:
    """Stage both files as sibling temps before replacing either destination."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path.parent.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, Path]] = []
    try:
        for dest, content in ((out_path, md_content), (sidecar_path, json_content)):
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=dest.parent,
                prefix=f".{dest.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                staged.append((Path(handle.name), dest))
                handle.write(content)
        for tmp_path, dest in staged:
            os.replace(tmp_path, dest)
    except BaseException:
        for tmp_path, _ in staged:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render verified architecture-review JSON into Markdown and JSON sidecar artifacts.",
        epilog=SCHEMA_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", default="-", help="Path to review payload JSON file, or '-' for stdin (default: '-').")
    parser.add_argument("--out", default=None, help="Override Markdown output path (default: payload.artifact or docs/architecture-review.md).")
    parser.add_argument("--sidecar", default=None, help="Override JSON sidecar output path (default: <out without .md>.json).")
    parser.add_argument("--validate-only", action="store_true", help="Validate input JSON and print counts without writing files.")
    return parser.parse_args(argv)


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant {token!r} is not allowed")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    try:
        raw_text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Error reading input {args.input!r}: {exc}", file=sys.stderr)
        return 1

    if not raw_text.strip():
        print("Error: input JSON is empty. Pass --input <file> or pipe JSON to stdin.", file=sys.stderr)
        return 1

    try:
        payload = json.loads(raw_text, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"Error parsing input JSON: {exc}", file=sys.stderr)
        return 1

    data, errors, warnings = validate_and_normalize(payload, out_override=args.out, sidecar_override=args.sidecar)
    for warning in warnings:
        print(f"Warning: {warning}", file=sys.stderr)

    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"- {err}", file=sys.stderr)
        print("Fix the fields above and rerun render_review.py (pass --help for the schema).", file=sys.stderr)
        return 1

    md_content, md_count = render_markdown(data)
    json_content = render_sidecar(data)

    expected_count = len(data["findings"])
    json_count = len(json.loads(json_content)["findings"])
    if md_count != expected_count or json_count != expected_count:
        print(
            f"Internal consistency error: expected {expected_count} findings, "
            f"rendered {md_count} in Markdown and {json_count} in JSON.",
            file=sys.stderr,
        )
        return 1

    if not args.validate_only:
        try:
            _write_pair(Path(data["artifact"]), md_content, Path(data["sidecar"]), json_content)
        except OSError as exc:
            print(f"Error writing output artifacts ({data['artifact']}, {data['sidecar']}): {exc}", file=sys.stderr)
            return 1

    print(
        json.dumps(
            {
                "artifact": data["artifact"],
                "sidecar": data["sidecar"],
                "mode": data["mode"],
                "validatedOnly": args.validate_only,
                "counts": count_severities(data["findings"]),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
