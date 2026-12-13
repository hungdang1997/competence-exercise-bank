"""Validate every question template in the exercise bank.

Usage: python tools/validate.py   (from the exercise-bank folder)
Exit code 1 if any problem is found.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ["id", "track", "skill", "title", "levels"]
LEVEL_REQUIRED = ["level", "id", "learn_ref", "spec_ref", "trace", "question", "options", "answer", "reasoning"]
TX_IDS = {"7DF", "7E0", "7E1"}
RX_IDS = {"7E8", "7E9"}


def parse_line(line: str):
    parts = str(line).split()
    return float(parts[0]), parts[1].upper(), [p.upper() for p in parts[2:]]


def check_trace(trace: list, where: str, errors: list):
    pending_ff: dict[str, list[int]] = {}  # sender id -> [expected total, received]
    last_t = -1.0
    for raw in trace:
        try:
            t, can_id, data = parse_line(raw)
        except Exception:
            errors.append(f"{where}: unreadable trace line '{raw}'"); continue
        if can_id not in TX_IDS | RX_IDS:
            errors.append(f"{where}: unknown CAN ID {can_id}")
        if t < last_t:
            errors.append(f"{where}: timestamps go backwards at '{raw}'")
        last_t = t
        if len(data) > 8:
            errors.append(f"{where}: more than 8 bytes in '{raw}'")
        if not data or "??" in data:
            continue
        pci = int(data[0], 16)
        kind = pci >> 4
        if kind == 0:  # single frame
            if pci != len(data) - 1:
                errors.append(f"{where}: SF length {pci} but {len(data) - 1} bytes in '{raw}'")
        elif kind == 1:  # first frame
            total = ((pci & 0xF) << 8) | int(data[1], 16)
            pending_ff[can_id] = [total, len(data) - 2]
        elif kind == 2:  # consecutive frame
            if can_id not in pending_ff:
                errors.append(f"{where}: CF without FF in '{raw}'"); continue
            pending_ff[can_id][1] += len(data) - 1
            total, got = pending_ff[can_id]
            if got >= total:
                if got > total and len(data) - 1 - (got - total) < 1:
                    errors.append(f"{where}: CF has extra bytes in '{raw}'")
                if got > total:
                    errors.append(f"{where}: FF announced {total} bytes, frames carry {got} (last '{raw}')")
                del pending_ff[can_id]
    for can_id, (total, got) in pending_ff.items():
        if not any("??" in str(l) for l in trace) and got < total:
            # Allowed only when the exercise is about an aborted transfer.
            errors.append(f"{where}: FF from {can_id} announced {total} bytes, only {got} sent (ok if intended)")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    seen_ids: set[str] = set()
    files = sorted(ROOT.glob("*/**/*.yaml"))
    for f in files:
        rel = f.relative_to(ROOT)
        try:
            doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            errors.append(f"{rel}: YAML error {e}"); continue
        for k in REQUIRED:
            if k not in doc:
                errors.append(f"{rel}: missing '{k}'")
        levels = doc.get("levels", [])
        if sorted(l.get("level") for l in levels) != [1, 2, 3, 4, 5]:
            errors.append(f"{rel}: must have levels 1..5 exactly once")
        for ids in [doc.get("id")] + [l.get("id") for l in levels]:
            if ids in seen_ids:
                errors.append(f"{rel}: duplicate id {ids}")
            seen_ids.add(ids)
        for lv in levels:
            where = f"{rel} L{lv.get('level')}"
            for k in LEVEL_REQUIRED:
                if k not in lv:
                    errors.append(f"{where}: missing '{k}'")
            if lv.get("answer") not in (lv.get("options") or {}):
                errors.append(f"{where}: answer not in options")
            local: list[str] = []
            check_trace(lv.get("trace", []), where, local)
            for e in local:
                (warnings if "ok if intended" in e else errors).append(e)
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print(f"{len(files)} files, {len(seen_ids)} ids, {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
