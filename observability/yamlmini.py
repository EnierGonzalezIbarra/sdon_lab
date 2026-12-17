#!/usr/bin/env python3
"""yamlmini.py — stdlib-only YAML SUBSET emitter/parser for manifest.yaml.

Why this exists: plan §9.1 requires `manifest.yaml`; the lab is stdlib-only
(no PyYAML). This module implements exactly the subset the run store needs —
nested maps, lists of scalars, lists of flat maps, and scalars (string /
int / float / bool / null) — with JSON-compatible quoting so the format is
deterministic and round-trips.

LIMITS (declared): no multi-line strings, no anchors/aliases, no comments,
no flow-style collections beyond what dumps() emits. Manifests never use
them. Round-trip is tested in observability/tests.sh (a subset that does not
round-trip is a broken subset).
"""

from __future__ import annotations

import json


def _scalar(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v))  # double-quoted, JSON escapes == YAML-safe


def dumps(obj, indent: int = 0) -> str:
    """Emit the YAML subset. Keys sorted (deterministic output)."""
    pad = "  " * indent
    out = []
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        for k in sorted(obj):
            v = obj[k]
            ks = json.dumps(str(k))
            if isinstance(v, dict):
                out.append(f"{pad}{ks}:" + (" {}" if not v else ""))
                if v:
                    out.append(dumps(v, indent + 1))
            elif isinstance(v, list):
                out.append(f"{pad}{ks}:" + (" []" if not v else ""))
                if v:
                    out.append(_dumps_list(v, indent + 1))
            else:
                out.append(f"{pad}{ks}: {_scalar(v)}")
    elif isinstance(obj, list):
        out.append(_dumps_list(obj, indent))
    else:
        out.append(pad + _scalar(obj))
    return "\n".join(out) + "\n"


def _dumps_list(items, indent: int) -> str:
    pad = "  " * indent
    out = []
    for it in items:
        if isinstance(it, dict) and it:
            # flat map in a list: first sorted key on the dash line, rest at +2
            keys = sorted(it)
            out.append(f"{pad}- {json.dumps(str(keys[0]))}: {_scalar(it[keys[0]])}")
            for k in keys[1:]:
                out.append(f"{pad}  {json.dumps(str(k))}: {_scalar(it[k])}")
        elif isinstance(it, list):
            out.append(f"{pad}-")
            out.append(_dumps_list(it, indent + 1))
        else:
            out.append(f"{pad}- {_scalar(it)}")
    return "\n".join(out)


# -------------------------------------------------------------------------- #
# parser (inverse subset): clean recursive descent over (indent, content)     #
# -------------------------------------------------------------------------- #


def _parse_scalar(s: str):
    s = s.strip()
    if s == "":
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return s  # bare word -> string (dumper never emits these)


def _split_key(content: str):
    """Split 'key: value' at the first colon outside a quoted key. Returns
    (key_str, value_str) or None if not a key: value line."""
    if content.startswith("- "):
        return None
    if content.startswith('"'):
        # quoted key: find the closing quote
        i = 1
        while i < len(content):
            if content[i] == "\\":
                i += 2
                continue
            if content[i] == '"':
                break
            i += 1
        key_raw = content[: i + 1]
        rest = content[i + 1 :]
    else:
        j = content.find(":")
        if j < 0:
            return None
        key_raw, rest = content[:j], content[j:]
    if not rest.startswith(":"):
        return None
    try:
        key = json.loads(key_raw) if key_raw.startswith('"') else key_raw
    except json.JSONDecodeError:
        key = key_raw
    return str(key), rest[1:].strip()


def loads(text: str):
    """Parse the YAML subset back to Python objects. Round-trip guaranteed
    for anything dumps() emits."""
    lines = []
    for ln in text.split("\n"):
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        lines.append((len(ln) - len(ln.lstrip()), ln.strip()))
    if not lines:
        return None
    value, pos = _parse_node(lines, 0, lines[0][0])
    if pos != len(lines):
        raise ValueError(f"yamlmini: unconsumed input at line {lines[pos][1]!r}")
    return value


def _parse_node(lines, pos: int, indent: int):
    if pos >= len(lines):
        return None, pos
    content = lines[pos][1]
    if content == "-" or content.startswith("- "):
        return _parse_list(lines, pos, indent)
    return _parse_map(lines, pos, indent)


def _parse_map(lines, pos: int, indent: int):
    result = {}
    while pos < len(lines):
        ind, content = lines[pos]
        if ind < indent or content.startswith("- "):
            break
        if ind > indent:
            raise ValueError(f"yamlmini: unexpected indent at {content!r}")
        kv = _split_key(content)
        if kv is None:
            raise ValueError(f"yamlmini: cannot parse line {content!r}")
        key, val = kv
        pos += 1
        if val == "":
            # value is a nested block on following, more-indented lines
            if pos < len(lines) and lines[pos][0] > indent:
                result[key], pos = _parse_node(lines, pos, lines[pos][0])
            else:
                result[key] = None
        else:
            result[key] = _parse_scalar(val)
    return result, pos


def _parse_list(lines, pos: int, indent: int):
    result = []
    while pos < len(lines):
        ind, content = lines[pos]
        if ind < indent or not (content == "-" or content.startswith("- ")):
            break
        if ind > indent:
            raise ValueError(f"yamlmini: unexpected list indent at {content!r}")
        body = content[2:].strip() if content.startswith("- ") else ""
        pos += 1
        if body == "":
            if pos < len(lines) and lines[pos][0] > indent:
                item, pos = _parse_node(lines, pos, lines[pos][0])
                result.append(item)
            else:
                result.append(None)
        elif _split_key(body) is not None:
            # map item: "- key: value" then continuation keys at indent+2
            item = {}
            key, val = _split_key(body)
            item[key] = _parse_scalar(val) if val else None
            while pos < len(lines) and lines[pos][0] == indent + 2:
                kv = _split_key(lines[pos][1])
                if kv is None or lines[pos][1].startswith("- "):
                    break
                item[kv[0]] = _parse_scalar(kv[1])
                pos += 1
            result.append(item)
        else:
            result.append(_parse_scalar(body))
    return result, pos
