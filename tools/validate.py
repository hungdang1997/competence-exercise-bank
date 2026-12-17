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
COM_IDS = {"1A0", "2B0", "3C0", "ERRORFRAME"}   # COM training network (README)
E2E_DATA_ID = {"1A0": 0x0A15}                     # E2E Profile 1 Data ID per message


def crc8_p1(payload: list[int], data_id: int) -> int:
    """AUTOSAR E2E Profile 1 CRC (CRC-8 SAE J1850, poly 0x1D), Data ID low then high byte, start 0x00."""
    crc = 0
    for b in [data_id & 0xFF, data_id >> 8] + payload:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1D) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


# ------------------------------------------------------------------ COM practice topics (D36)
TOPIC_REQUIRED = ["id", "title", "learn_ref", "spec_ref", "task", "options", "answer", "reasoning"]
FM_CHART_KINDS = {"bit", "level", "hex", "value", "rx", "num", "analog", "diag"}
TOPIC_IDS = {"2B0", "2C0", "2D0", "2D1", "2D2", "2D3", "3C0", "3D0", "7E0", "7E8"}
RESTBUS_IDS = {"3D0", "7E0"}                 # sent by CANoe (Dir Tx); every other ID is a real ECU (Dir Rx)
TOPIC_DATA_ID = {"2B0": 0x1B20}              # E2E Profile 1 Data ID in the topic logs


def _crc8(data, poly, start, final_xor):
    crc = start
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ poly) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ final_xor


def _crc16_ccitt(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


# algo -> (expected CRC bytes from the payload, CRC bytes as sent)
CRC_ALGOS = {
    "j1850": lambda b: ([_crc8(b[1:8], 0x1D, 0xFF, 0xFF)], b[0:1]),        # byte 0 over bytes 1-7
    "crc8-07-tail": lambda b: ([_crc8(b[0:7], 0x07, 0x00, 0x00)], b[7:8]),  # byte 7 over bytes 0-6
    "crc16-ccitt": lambda b: (list(_crc16_ccitt(b[2:8]).to_bytes(2, "big")), b[0:2]),
}


def parse_log_row(raw: str):
    """'t chn ID Dir DLC bytes...' or 't chn RxErr|TxErr' (error frame: Dir only, empty ID)."""
    p = str(raw).split()
    if len(p) == 3 and p[2] in ("RxErr", "TxErr"):
        return float(p[0]), p[1], "", p[2], None, []
    t, chn, can_id, d, dlc = float(p[0]), p[1], p[2].upper(), p[3], int(p[4])
    return t, chn, can_id, d, dlc, [x.upper() for x in p[5:]]


def check_topic_log(v: dict, where: str, errors: list):
    log = v.get("log") or []
    if not log:
        errors.append(f"{where}: a COM practice variant always has a CAN log")
    crc_bad = set(v.get("crc_bad", []))
    chk = v.get("crc_check")
    last_t = -1.0
    for i, raw in enumerate(log):
        try:
            t, chn, can_id, d, dlc, data = parse_log_row(raw)
        except Exception:
            errors.append(f"{where}: unreadable log row {i} '{raw}'"); continue
        if t < last_t:
            errors.append(f"{where}: timestamps go backwards at row {i} '{raw}'")
        last_t = t
        if chn != "1":
            errors.append(f"{where}: row {i}: channel must be 1")
        if not can_id:
            continue                                   # error frame row
        if can_id not in TOPIC_IDS:
            errors.append(f"{where}: row {i}: unknown CAN ID {can_id} (topic network: {sorted(TOPIC_IDS)})")
        want_dir = "Tx" if can_id in RESTBUS_IDS else "Rx"
        if d != want_dir:
            errors.append(f"{where}: row {i}: {can_id} must have Dir {want_dir} (Rx = real ECU, Tx = restbus)")
        if not 0 <= dlc <= 8 or dlc != len(data):
            errors.append(f"{where}: row {i}: DLC {dlc} but {len(data)} data bytes")
            continue
        b = [int(x, 16) for x in data]
        ok = None
        if can_id in TOPIC_DATA_ID and len(b) >= 2:
            full = b[1:] + [0] * (8 - len(b))          # a short frame: CRC as computed over the full payload
            ok = crc8_p1(full, TOPIC_DATA_ID[can_id]) == b[0]
        elif chk and can_id in chk.get("ids", []) and len(b) == 8:
            want, got = CRC_ALGOS[chk["algo"]](b)
            ok = want == list(got)
        if ok is None:
            continue
        if ok and i in crc_bad:
            errors.append(f"{where}: row {i} listed in crc_bad but its CRC is correct")
        if not ok and i not in crc_bad:
            errors.append(f"{where}: row {i} has a wrong CRC '{raw}' (list the row in crc_bad if intended)")
    for i in crc_bad:
        if i >= len(log):
            errors.append(f"{where}: crc_bad row {i} is outside the log")


def check_requirements(reqs, where: str, errors: list):
    for r in reqs or []:
        if isinstance(r, dict):
            if not isinstance(r.get("t"), str) or not all(isinstance(s, str) for s in r.get("sub", [])):
                errors.append(f"{where}: a nested requirement needs t: text and sub: [text, ...]")
        elif not isinstance(r, str):
            errors.append(f"{where}: requirements are text lines")


def check_topic(doc: dict, rel, errors: list, seen_ids: set):
    """COM practice topic (D36): variants without levels; requirements, task, log, 4 options."""
    variants = doc.get("variants") or []
    if not variants:
        errors.append(f"{rel}: a topic needs at least one variant")
    check_requirements(doc.get("requirements"), str(rel), errors)
    for n, v in enumerate(variants, 1):
        where = f"{rel} V{n}"
        for k in TOPIC_REQUIRED:
            if k not in v:
                errors.append(f"{where}: missing '{k}'")
        if v.get("level") not in (1, 2, 3, 4, 5):
            errors.append(f"{where}: level must be 1..5 (difficulty rubric: docs/difficulty-rubric.md in the app repo)")
        if v.get("id") in seen_ids:
            errors.append(f"{rel}: duplicate id {v.get('id')}")
        seen_ids.add(v.get("id"))
        fm = doc.get("track") == "FM"
        if not fm and not (v.get("requirements") or doc.get("requirements")):
            errors.append(f"{where}: no requirements (variant or topic level)")
        check_requirements(v.get("requirements"), where, errors)
        if sorted(v.get("options") or {}) != ["A", "B", "C", "D"]:
            errors.append(f"{where}: needs exactly the four options A to D")
        if v.get("answer") not in (v.get("options") or {}):
            errors.append(f"{where}: answer not in options")
        code = v.get("code")
        if code is not None and (code.get("lang") not in ("python", "capl") or not code.get("text")):
            errors.append(f"{where}: code needs lang (python | capl) and text")
        if v.get("crc_check") and v["crc_check"].get("algo") not in CRC_ALGOS:
            errors.append(f"{where}: unknown crc_check algo (known: {sorted(CRC_ALGOS)})")
        if "#" not in str(v.get("learn_ref", "")):
            errors.append(f"{where}: learn_ref must name a Learn page and section (page#section)")
        if fm:
            check_fm_variant(v, where, errors)
        else:
            check_topic_log(v, where, errors)


def check_fm_variant(v: dict, where: str, errors: list):
    """FM practice topic: a fault-list row (faulttable) and one reaction chart (fmchart) per option."""
    fault = v.get("fault") or {}
    if fault.get("type") != "faulttable" or not fault.get("formats"):
        errors.append(f"{where}: an FM variant needs fault: a faulttable visual with formats")
        ec = v.get("ec") or {}
        if ec.get("type") != "eclogic" or not ec.get("conditions") or not ec.get("groups"):
            errors.append(f"{where}: an FM variant needs ec: an eclogic table (conditions and groups)")
    for f in fault.get("formats", []):
        if any(len(r) != len(f.get("head", [])) for r in f.get("rows", [])):
            errors.append(f"{where}: fault format '{f.get('name')}': every row needs one cell per head column")
    # either one reaction chart per option (charts A to D), or text options with an optional observed chart (chart:)
    charts = dict(v.get("charts") or {})
    if charts and sorted(charts) != ["A", "B", "C", "D"]:
        errors.append(f"{where}: FM charts must be A to D (one reaction chart per option)")
    if not charts and not all(isinstance(o, str) and len(o) > 20 for o in (v.get("options") or {}).values()):
        errors.append(f"{where}: an FM variant without reaction charts needs full-sentence text options")
    if v.get("chart"):
        charts["stem"] = v["chart"]
    for k, c in charts.items():
        if c.get("type") != "fmchart" or not c.get("rows"):
            errors.append(f"{where}: chart {k} must be an fmchart with rows")
            continue
        t0, t1 = c.get("t", [0, 0])
        for r in c["rows"]:
            if r.get("kind") not in FM_CHART_KINDS:
                errors.append(f"{where}: chart {k}: row '{r.get('label')}' has unknown kind")
            ts = [s[0] for s in r.get("steps", [])]
            if ts != sorted(ts) or any(not t0 <= t <= t1 for t in ts):
                errors.append(f"{where}: chart {k}: row '{r.get('label')}' steps must rise inside t")


def parse_line(line):
    if isinstance(line, dict):
        line = line.get("l", "")
    parts = str(line).split()
    return float(parts[0]), parts[1].upper(), [p.upper() for p in parts[2:]]


def check_com_trace(trace: list, where: str, errors: list, crc_bad: set):
    if not trace:
        errors.append(f"{where}: COM exercises always show a CAN log (trace is empty)")
    last_t = -1.0
    for i, raw in enumerate(trace):
        try:
            t, can_id, data = parse_line(raw)
        except Exception:
            errors.append(f"{where}: unreadable trace line '{raw}'"); continue
        if can_id not in COM_IDS | TX_IDS | RX_IDS:
            errors.append(f"{where}: unknown CAN ID {can_id} (COM network: {sorted(COM_IDS)}, plus diagnostic IDs)")
        if t < last_t:
            errors.append(f"{where}: timestamps go backwards at '{raw}'")
        last_t = t
        if can_id == "ERRORFRAME" or can_id in TX_IDS | RX_IDS:
            continue   # diagnostic frames are written without padding, as in the UDS files
        if len(data) != 8:
            errors.append(f"{where}: COM frames carry 8 bytes, got {len(data)} in '{raw}'")
            continue
        if can_id in E2E_DATA_ID and "??" not in data:
            b = [int(x, 16) for x in data]
            ok = crc8_p1(b[1:], E2E_DATA_ID[can_id]) == b[0]
            if ok and i in crc_bad:
                errors.append(f"{where}: line {i} listed in crc_bad but its CRC is correct")
            if not ok and i not in crc_bad:
                errors.append(f"{where}: wrong E2E CRC in '{raw}' (want {crc8_p1(b[1:], E2E_DATA_ID[can_id]):02X}; list the line index in crc_bad if intended)")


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
        if doc.get("scoring") == "topic":
            for k in ["id", "track", "skill", "title", "variants"]:
                if k not in doc:
                    errors.append(f"{rel}: missing '{k}'")
            if doc.get("id") in seen_ids:
                errors.append(f"{rel}: duplicate id {doc.get('id')}")
            seen_ids.add(doc.get("id"))
            check_topic(doc, rel, errors, seen_ids)
            continue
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
            if doc.get("track") == "COM":
                check_com_trace(lv.get("trace", []), where, local, set(lv.get("crc_bad", [])))
            else:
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
