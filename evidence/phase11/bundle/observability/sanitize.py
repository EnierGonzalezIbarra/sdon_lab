#!/usr/bin/env python3
"""sanitize.py — credential sanitization for captured evidence (plan §9.3:
"Never put credentials, tokens, or secrets in evidence. Sanitize sensitive
headers before saving HTTP traces." TASK-A6-002 step 5).

Policy (strict, declared): NO credential material in any captured artifact —
including the ONOS default onos/rocks. The runbook documents onos/rocks as a
PUBLIC default (docs/runbook.md §Credentials), but the capture rule is
uniform: anything matching a credential pattern is redacted to
<REDACTED:CREDENTIAL> before the file is written into a run directory.
Findings are recorded (pattern name + file + line number) in a sanitize
report — NEVER the secret value itself.

Scope: text files only (binary files are skipped, decode-guarded). Applied
by run_store.finalize() to every text file in the run directory, and usable
standalone:

    python3 observability/sanitize.py --check DIR     # scan, exit 1 on findings
    python3 observability/sanitize.py --redact DIR    # scan + redact in place

Tested with synthetic secrets in observability/tests.sh (a redactor that
misses its own test secret is a broken redactor).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REDACTED = "<REDACTED:CREDENTIAL>"

# Ordered, named patterns. Each MUST round-trip through the tests.sh
# synthetic-secret battery. Patterns are deliberately narrow (false negatives
# are a real risk; false positives on prose are acceptable — redaction is
# lossless for analysis because findings record location, not value).
PATTERNS = [
    # HTTP Authorization headers (basic/bearer) in traces, transcripts, logs
    (
        "authorization-header",
        re.compile(r"(?i)\b(authorization)\s*:\s*(basic|bearer)\s+[A-Za-z0-9=+/_.\-]+"),
    ),
    # curl basic-auth flags: -u user:pass / --user user:pass
    # (the negative lookahead skips values that are ALREADY the redaction
    # marker — the marker contains ':' so the value classes would otherwise
    # re-match it on a re-scan)
    (
        "curl-basic-auth",
        re.compile(
            r"(?<![\w-])(-u|--user)(\s+)(?!<REDACTED:CREDENTIAL>)[^\s:]+:[^\s]+"
        ),
    ),
    # JSON-style secret fields (lookahead: never re-match the marker itself)
    (
        "secret-field",
        re.compile(
            r'''(?i)("(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)")(\s*:\s*)(?!"<REDACTED:CREDENTIAL>")"[^"]*"'''
        ),
    ),
    # standalone bearer tokens
    ("bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]{8,}=*")),
    # URLs with embedded userinfo: http://user:pass@host
    # (lookahead: never re-match the marker itself)
    (
        "url-userinfo",
        re.compile(r"://(?!<REDACTED:CREDENTIAL>)([^/\s:@]+):([^/\s@]+)@"),
    ),
]


def scan_text(text: str):
    """Return (cleaned_text, findings). findings: [{pattern, line}] — never
    the secret value."""
    findings = []
    out = []
    for lineno, line in enumerate(text.split("\n"), 1):
        cleaned = line
        for name, pat in PATTERNS:

            def _sub(m, _name=name):
                findings.append({"pattern": _name, "line": lineno})
                if _name == "curl-basic-auth":
                    return m.group(1) + m.group(2) + REDACTED
                if _name == "secret-field":
                    return m.group(1) + m.group(2) + '"' + REDACTED + '"'
                if _name == "url-userinfo":
                    return "://" + REDACTED + "@"
                if _name == "authorization-header":
                    return m.group(1) + ": " + m.group(2) + " " + REDACTED
                return REDACTED

            cleaned = pat.sub(_sub, cleaned)
        out.append(cleaned)
    return "\n".join(out), findings


def _is_probably_text(path: Path) -> bool:
    try:
        data = path.read_bytes()[:4096]
    except OSError:
        return False
    return b"\x00" not in data


def scan_file(path: Path, redact: bool = True):
    """Scan one file. Returns (redacted: bool, findings). With
    redact=True the cleaned file is written back IN PLACE (finalize uses
    this for run-dir files); with redact=False the scan is READ-ONLY
    (--check mode: report findings, change nothing)."""
    if not _is_probably_text(path):
        return False, []
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return False, []
    cleaned, findings = scan_text(text)
    if findings and redact:
        path.write_text(cleaned, encoding="utf-8")
        return True, findings
    return bool(findings), findings


def scan_dir(root, exclude_names=(".git",), redact: bool = True):
    """Scan every text file under root. Returns report dict:
    {files_scanned, files_redacted, findings: [{file, pattern, line}]}.
    The report NEVER contains secret values. redact=False = read-only."""
    root = Path(root)
    files_scanned = 0
    files_redacted = 0
    all_findings = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in exclude_names for part in path.relative_to(root).parts):
            continue
        files_scanned += 1
        redacted, findings = scan_file(path, redact=redact)
        if redacted:
            files_redacted += 1
        for f in findings:
            all_findings.append({"file": str(path.relative_to(root)), **f})
    return {
        "files_scanned": files_scanned,
        "files_redacted": files_redacted,
        "findings": all_findings,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dir")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument(
        "--check",
        action="store_true",
        help="scan only; exit 1 if any credential pattern found",
    )
    g.add_argument(
        "--redact",
        action="store_true",
        help="scan + redact in place; print report JSON",
    )
    args = ap.parse_args(argv)
    # --check is READ-ONLY (reports findings, changes nothing); --redact
    # writes the cleaned files back.
    report = scan_dir(args.dir, redact=args.redact)
    if args.redact:
        print(json.dumps(report, indent=2))
        return 0
    if report["findings"]:
        print(json.dumps(report, indent=2))
        print(f"SANITIZE CHECK: FAIL ({len(report['findings'])} finding(s))")
        return 1
    print("SANITIZE CHECK: PASS (no credential patterns found)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
