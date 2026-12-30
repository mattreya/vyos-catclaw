#!/usr/bin/env python3
"""Standalone SHA-256 integrity & attestation verifier for CCNP_MCP.

Verifies every tracked source file in mcp-servers/ccnp-mcp/ against CHECKSUMS.sha256
and ATTESTATION.json (including the deterministic bundle_sha256 digest and checks
for unexpected/tampered Python source files).

Usage:
    python3 mcp-servers/ccnp-mcp/verify_attestation.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SELF_EXCLUDED = {"ATTESTATION.json", "CHECKSUMS.sha256", "verify_attestation.py"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_bundle_sha256(checksums_text: str) -> str:
    normalized = "\n".join(line.strip() for line in checksums_text.splitlines() if line.strip()) + "\n"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def verify(root: Path = ROOT) -> tuple[bool, list[str]]:
    errors: list[str] = []
    att_path = root / "ATTESTATION.json"
    chk_path = root / "CHECKSUMS.sha256"

    if not att_path.is_file():
        return False, [f"Missing {att_path}"]
    if not chk_path.is_file():
        return False, [f"Missing {chk_path}"]

    att = json.loads(att_path.read_text(encoding="utf-8"))
    chk_text = chk_path.read_text(encoding="utf-8")

    # 1. Verify bundle_sha256 matches CHECKSUMS.sha256
    got_bundle = compute_bundle_sha256(chk_text)
    want_bundle = att.get("bundle_sha256", "")
    if got_bundle != want_bundle:
        errors.append(f"bundle_sha256 mismatch: expected {want_bundle}, got {got_bundle}")

    # 2. Verify every line in CHECKSUMS.sha256 and match against ATTESTATION.json
    chk_map: dict[str, str] = {}
    for line in chk_text.splitlines():
        s = line.strip()
        if not s:
            continue
        parts = s.split()
        if len(parts) != 2:
            errors.append(f"Malformed CHECKSUMS.sha256 line: {s!r}")
            continue
        digest, rel = parts[0], parts[1].lstrip("./")
        chk_map[rel] = digest

    att_files: dict[str, dict] = att.get("files") or {}
    if set(chk_map.keys()) != set(att_files.keys()):
        errors.append(
            f"File list mismatch between CHECKSUMS.sha256 ({sorted(chk_map)}) and ATTESTATION.json ({sorted(att_files)})"
        )

    for rel, expected_hash in sorted(chk_map.items()):
        fpath = root / rel
        if not fpath.is_file():
            errors.append(f"Missing attested file: {rel}")
            continue
        actual_hash = sha256_file(fpath)
        if actual_hash != expected_hash:
            errors.append(f"SHA-256 mismatch for {rel}: expected {expected_hash}, got {actual_hash}")
        att_entry = att_files.get(rel) or {}
        if att_entry.get("sha256") != expected_hash:
            errors.append(f"ATTESTATION.json hash mismatch for {rel}")
        if att_entry.get("bytes") != fpath.stat().st_size:
            errors.append(f"Byte-size mismatch for {rel}: expected {att_entry.get('bytes')}, got {fpath.stat().st_size}")

    # 3. Detect unexpected executable Python files added to the server directory
    for p in sorted(root.glob("*.py")):
        if p.name not in SELF_EXCLUDED and p.name not in chk_map:
            errors.append(f"Unattested Python file detected: {p.name}")

    return (len(errors) == 0), errors


def main() -> int:
    ok, errors = verify()
    att = json.loads((ROOT / "ATTESTATION.json").read_text(encoding="utf-8")) if (ROOT / "ATTESTATION.json").is_file() else {}
    if ok:
        print(
            f"PASS: CCNP_MCP v{att.get('version', '?')} attestation verified "
            f"({len(att.get('files', {}))} files, bundle_sha256={att.get('bundle_sha256', '')[:16]}...)"
        )
        return 0
    print("FAIL: CCNP_MCP attestation verification failed:", file=sys.stderr)
    for err in errors:
        print(f"  - {err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
