# Exercise bank

Question templates for the self-learning platform. One YAML file per question template; each template has 5 levels (difficulty 1 to 5), except the COM practice topics, which have variants without levels (D36).
This folder is its own Git repository (decision D24). The web app backend reads it; editing questions never needs app code changes.

## Layout
```
exercise-bank/
  cd/uds/q01-0x10-session-control.yaml
  cd/uds/...
  tools/validate.py        # run before every commit
```

## File format
```yaml
id: cd-uds-0x10                 # unique, never reuse
track: CD                       # COM | CD | FM
skill: uds/0x10                 # skill tag (matches the Learn page)
title: 0x10 DiagnosticSessionControl
config: [...]                   # dummy ECU facts the learner needs
levels:
  - level: 1                    # 1..5, each exactly once
    id: cd-uds-0x10-L1          # unique variant id (XP / mastery key)
    tags: [format, p2-p2star]
    learn_ref: cd/uds/0x10#format   # Learn page + section to re-read
    spec_ref: ISO 14229-1 §9.2.3, Table 29
    trace:                      # "time  CAN-ID  bytes"  (padding 0xCC added by the app)
      - 1.217 7E8 06 50 03 00 32 01 F4
    question: What does this frame mean?
    options: {A: ..., B: ..., C: ..., D: ...}
    answer: B
    reasoning: >                # worked reasoning shown after a wrong answer
      ...
```

## COM practice topics (D36)
`com/practice/t1-transmission.yaml`, `t2-crc.yaml`, `t3-bus-off.yaml`: one file per topic, variants without levels.
Source of the content: `docs/com-exercises-draft.md` in the app repo. Scored per topic (D36), not per level.
```yaml
id: com-topic-tx
track: COM
skill: com/topic-tx
scoring: topic                  # marks a D36 topic: `variants:` instead of `levels:`
title: Verify ECU A's transmission
config: [...]                   # training network facts shown above every variant
requirements: [...]             # optional: shared by every variant (topic 3)
variants:
  - id: com-topic-tx-1          # unique variant id, never reuse
    title: Cycle time
    learn_ref: com/tx/can-frame#purpose
    spec_ref: Training requirement REQ-TX-01
    requirements:               # text lines, or {t: text, sub: [text, ...]} for a nested list
      - "REQ-TX-01: ..."
    task: Check the cycle time of `2B0`. Which frame breaks REQ-TX-01?
    code: {lang: python | capl, text: "..."}   # optional (CRC variants)
    crc_check: {algo: j1850 | crc8-07-tail | crc16-ccitt, ids: [2D0]}   # optional, checked by validate.py
    crc_bad: [2]                # log rows (0-based) whose CRC is wrong on purpose
    log:                        # complete CANoe rows, never compressed
      - "0.000000 1 2B0 Rx 8 19 03 02 03 20 00 00 00"   # time chn ID Dir DLC data (DLC = number of bytes, 0..8)
      - "1.000000 1 RxErr"                              # error frame: Dir only, empty ID
    options: {A: ..., B: ..., C: ..., D: ...}
    answer: B
    reasoning: text, or a list of bullets
```
Log rules: `Rx` = a frame a real ECU sent (ECU A, ECU C), `Tx` = a frame the restbus (CANoe) sent (`3D0`, `7E0`);
`RxErr` / `TxErr` = error frame on a frame a real ECU / the restbus sent. `2B0` carries an E2E Profile 1 CRC with
Data ID `1B20`; `validate.py` checks it on every row.

Trace rules: CANoe `.asc` style, diagnostic frames only, dummy values.
`??` bytes mark the frame the learner must predict.
Tx IDs (tester side): 7DF (functional), 7E0, 7E1. Rx IDs (ECU side): 7E8, 7E9.

## Shared dummy ECU config
- ECU A: request 0x7E0, response 0x7E8. ECU B: request 0x7E1, response 0x7E9. Functional 0x7DF.
- Classic CAN, DLC 8, padding 0xCC.
- P2 = 50 ms, P2* = 5000 ms, S3 = 5 s (S3 value to be checked against ISO 14229-2).
- Services 0x28, 0x2E, 0x85 supported in extendedDiagnosticSession only. 0x27 and 0x31 supported in extended and programming sessions. 0x34, 0x36, 0x37 in programming only.
- Security level 0x01/0x02 (extended), 0x11/0x12 (programming). Max 3 failed attempts, then 10 s delay. Delay also restarts at power-up if the last attempt failed.
- DIDs: F186 active session (1 byte), F190 VIN (17 bytes, write needs security), 0100 feature config (2 bytes, writable in extended without security), 1234 supported by ECU B only.

## Validate
```
python tools/validate.py
```
Checks: 5 levels per file (topics: 4 options, requirements, log rows with Dir and DLC, CRCs), unique ids, answer in options, single-frame PCI matches length, first-frame length matches the consecutive frames.
