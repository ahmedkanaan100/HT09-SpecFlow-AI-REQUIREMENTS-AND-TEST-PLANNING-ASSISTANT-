# Week 7: version-diff spot check (Ali Aljasim)

Tool: `python -m specflow_extract.version_diff OLD NEW [--expect key.json] [--markdown]`, with default thresholds: match 0.85, low 0.60, anchor 0.70.
Pairs: `extraction/tests/fixtures/versions/<pair>/`, regenerated with `extraction/scripts/make_version_pairs.py`. Each pair has at least one unchanged, modified, added, removed and moved requirement.

The **answer key** (`expected.json` in each pair folder) was written from the edits made to create v2, not from the tool's output. The *Expected* column compares each diff row with that key.

**Ali's verdict** is left blank for the manual check: mark each row correct or incorrect, and note any row where you disagree with the key.

```
cd <repo root>
PYTHONPATH=extraction python -m specflow_extract.version_diff \
  extraction/tests/fixtures/versions/door_controller/door_controller_spec_v1.pdf \
  extraction/tests/fixtures/versions/door_controller/door_controller_spec_v2.pdf \
  --expect extraction/tests/fixtures/versions/door_controller/expected.json --markdown
# same for parking_srs/parking_srs_v{1,2}.txt and interface_table/interface_spec_v{1,2}.docx
```

## Match accuracy

| Pair | Format | Key rows | Diff rows | Correct | Accuracy* |
|---|---|---|---|---|---|
| Door controller SRS | PDF (2 pages, headers/footers) | 18 | 19 | 17 | **85.0%** (17/20) |
| Campus parking SRS | TXT | 14 | 14 | 14 | **100%** (14/14) |
| Interface table | DOCX (id column) | 6 | 6 | 6 | **100%** (6/6) |
| **All** | | 38 | 39 | 37 | **92.5%** (37/40) |

\* Accuracy = correct key rows / (key rows + diff rows that pair texts the key does not contain). A wrong pairing is therefore counted against the tool once for the missed row and once for each spurious row.

**The one error** is door controller row 13 plus row 18. `The dashboard shall load quickly.` was rewritten as `The dashboard shall load within 3 seconds of operator login.`. The lexical similarity is 0.57. That is below `low_threshold` (0.60) and below `anchor_threshold` (0.70), even though both sentences sit in the same slot (section 3, second requirement). So the diff reports *removed* plus *added* instead of *modified*.

Consequences:
- The old id is retired.
- The old findings and tests are flagged `requirement_removed`, so they are still surfaced for review and nothing is lost.
- The new text gets a fresh id and fresh analysis.

## Threshold sensitivity (same three pairs)

| match | low | anchor | door_controller | parking_srs | interface_table | total |
|---|---|---|---|---|---|---|
| **0.85** | **0.60** | **0.70** (default) | 17/20 | 14/14 | 6/6 | 37/40 (92%) |
| 0.85 | 0.60 | 0.55 | 18/18 | 14/14 | 6/6 | 38/38 (100%) |
| 0.85 | 0.50 | 0.70 | 18/18 | 14/14 | 6/6 | 38/38 (100%) |
| 0.90 | 0.60 | 0.70 | 17/20 | 14/14 | 6/6 | 37/40 (92%) |
| 0.85 | 0.70 | 0.80 | 16/22 | 14/14 | 5/8 | 35/44 (80%) |
| 0.85 | 0.75 | 0.85 | 16/22 | 14/14 | 5/8 | 35/44 (80%) |

Lowering the anchor threshold to 0.55 would fix the one miss, but **I did not change the default**:
- These are three pairs I wrote myself, so tuning to them would be overfitting.
- Two unrelated requirements can score 0.74 (`The system shall log all events.` vs `The system shall lock all doors.`).
- Re-evaluate on real revisions of group documents. Every anchored or similarity match below 0.85 is already flagged `low_confidence` for the reviewer.

Real replacements in these pairs score 0.17–0.35 (e.g. `tamper switch…` vs `door left unlocked…`: 0.20), well below the low threshold.

## Flagging check (end to end with detection's real database)

This run used Amyn's pipeline with the offline mock client:
1. Run the pipeline on door controller v1 (5 findings, 17 tests).
2. Approve the test of the relay requirement in SQLite, as the reviewer UI would.
3. Run `version_diff v1.json door_controller_spec_v2.pdf --db <that db> --handoff-out handoff.json`.

Result:
- 5 changed requirements, 4 flagged findings, **7 flagged test cases including the 1 approved test**.
- That test is still `approved` in the database. The DB is opened read-only.
- One flagged test (`TC-REQ-1D568CE899-1`, the unchanged buzzer requirement) was caught only through its pair finding with the modified `notify` requirement.

---

## Door controller SRS (PDF): `door_controller_spec_v1.pdf` -> `door_controller_spec_v2.pdf`

Edits: relay 500 to 300 ms; alarm source "tamper switch" replaced by "door left unlocked outside business hours"; (b) now notifies the building manager too; the dashboard-display requirement moved from 2.2 to 3; "load quickly" reworded; "keep the last 1000 events" deleted; firmware-update requirement added.
Summary: 11 unchanged, 2 modified (1 low confidence), 3 added, 3 removed, 1 moved.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-6D5B7500B0` | modified | anchored | 0.97 | The access controller shall energize the door-release relay within 500 ms of receiving a … | The access controller shall energize the door-release relay within 300 ms of receiving a … | correct |  |
| 2 | `REQ-03F205B99E` | unchanged | exact | 1.00 | The access controller shall log every badge read. | The access controller shall log every badge read. | correct |  |
| 3 | `REQ-8BEBF54678` | unchanged | exact | 1.00 | The access controller shall reject badges that are not in the allow-list. | The access controller shall reject badges that are not in the allow-list. | correct |  |
| 4 | `REQ-D24B79BF41` | unchanged | exact | 1.00 | The gateway shall forward events to the server. | The gateway shall forward events to the server. | correct |  |
| 5 | `REQ-B2254FBE6E` | unchanged | exact | 1.00 | The server must acknowledge them within 2 seconds. | The server must acknowledge them within 2 seconds. | correct |  |
| 6 | `REQ-E4E3A8CA6F` | unchanged | exact | 1.00 | The system shall support the following alarm sources: door forced open. | The system shall support the following alarm sources: door forced open. | correct |  |
| 7 | `REQ-51B24C195B` | unchanged | exact | 1.00 | The system shall support the following alarm sources: door held open longer than 30 secon… | The system shall support the following alarm sources: door held open longer than 30 secon… | correct |  |
| 8 | `REQ-43F6557A71` | added | - | - | - | The system shall support the following alarm sources: door left unlocked outside business… | correct |  |
| 9 | `REQ-1D568CE899` | unchanged | exact | 1.00 | On an alarm the system shall sound the local buzzer. | On an alarm the system shall sound the local buzzer. | correct |  |
| 10 | `REQ-C3B5F222B6` | modified (low conf.) | similarity | 0.66 | On an alarm the system shall notify the security desk. | On an alarm the system shall notify the security desk and the building manager. | correct |  |
| 11 | `REQ-6F7C943700` | unchanged | exact | 1.00 | On an alarm the system shall record the event with a timestamp. | On an alarm the system shall record the event with a timestamp. | correct |  |
| 12 | `REQ-267756399C` | unchanged | exact | 1.00 | The system shall encrypt all badge data in transit using TLS 1.2 or later. | The system shall encrypt all badge data in transit using TLS 1.2 or later. | correct |  |
| 13 | `REQ-61E31BA093` | added | - | - | - | The dashboard shall load within 3 seconds of operator login. | incorrect (not in key) |  |
| 14 | `REQ-08E7DB5EDF` | unchanged | exact | 1.00 | The controller must resume normal operation within 60 s after a power loss. | The controller must resume normal operation within 60 s after a power loss. | correct |  |
| 15 | `REQ-DC303471C4` | unchanged (moved) | exact | 1.00 | The dashboard should display active alarms, e.g. door forced open, in red. | The dashboard should display active alarms, e.g. door forced open, in red. | correct |  |
| 16 | `REQ-6ACB337449` | added | - | - | - | The controller shall support signed firmware updates over the network. | correct |  |
| 17 | `REQ-27A1B4278A` | removed | - | - | The system shall support the following alarm sources: tamper switch on the reader housing. | - | correct |  |
| 18 | `REQ-805ED86514` | removed | - | - | The dashboard shall load quickly. | - | incorrect (not in key) |  |
| 19 | `REQ-E8E4B72630` | removed | - | - | It should keep the last 1000 events in non-volatile memory. | - | correct |  |

## Campus parking SRS (TXT): `parking_srs_v1.txt` (= docs/sample_srs.txt, Version 1.0) -> `parking_srs_v2.txt`

Edits: the password-reset requirement moved to the top of 2.1; lockout after five changed to three failures; card payment deleted; export reworded; renewal reminder added; 500 changed to 1000 users; new 3.3 Security section with a salted-hash requirement.
Summary: 8 unchanged, 3 modified, 2 added, 1 removed, 1 moved. The doc_id `srs-gold-01` comes from the `Document:` header line.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-D06C965237` | unchanged (moved) | exact | 1.00 | Users must be able to reset their password from the login page. | Users must be able to reset their password from the login page. | correct |  |
| 2 | `REQ-41DF45163F` | unchanged | exact | 1.00 | The system shall allow students to register using their university email address. | The system shall allow students to register using their university email address. | correct |  |
| 3 | `REQ-2C66FA145B` | unchanged | exact | 1.00 | The system shall log all failed login attempts. | The system shall log all failed login attempts. | correct |  |
| 4 | `REQ-2DF769ECEA` | modified | similarity | 0.91 | The system shall lock the account after five consecutive failures. | The system shall lock the account after three consecutive failures. | correct |  |
| 5 | `REQ-9BE6F06AC5` | unchanged | exact | 1.00 | The system shall generate a digital permit within 10 seconds of a successful payment. | The system shall generate a digital permit within 10 seconds of a successful payment. | correct |  |
| 6 | `REQ-C489CDC699` | unchanged | exact | 1.00 | The system shall email a copy of the permit to the student. | The system shall email a copy of the permit to the student. | correct |  |
| 7 | `REQ-D06E2C9733` | modified | similarity | 0.89 | The administrator should be able to export the list of active permits to a CSV file. | The administrator should be able to export the list of active and expired permits to a CS… | correct |  |
| 8 | `REQ-0B1D0A2C5D` | added | - | - | - | The system shall send a renewal reminder to the student 14 days before a permit expires. | correct |  |
| 9 | `REQ-EC87B8E3C1` | unchanged | exact | 1.00 | The system shall respond to permit lookup requests within 2 seconds for 95% of requests. | The system shall respond to permit lookup requests within 2 seconds for 95% of requests. | correct |  |
| 10 | `REQ-F372D9EFC1` | modified | anchored | 0.93 | The SYSTEM SHALL support at least 500 concurrent users. | The SYSTEM SHALL support at least 1000 concurrent users. | correct |  |
| 11 | `REQ-7C16DD4CF3` | unchanged | exact | 1.00 | The interface should be easy to use. | The interface should be easy to use. | correct |  |
| 12 | `REQ-7B4B4468A7` | unchanged | exact | 1.00 | All pages must meet WCAG 2.1 AA accessibility guidelines. | All pages must meet WCAG 2.1 AA accessibility guidelines. | correct |  |
| 13 | `REQ-DA822AF50F` | added | - | - | - | All passwords shall be stored using a salted hash. | correct |  |
| 14 | `REQ-9B364D028F` | removed | - | - | The system shall support permit payment by credit card and debit card. | - | correct |  |

## Interface table (DOCX): `interface_spec_v1.docx` -> `interface_spec_v2.docx`

Requirements in a table with an id column (`IF-01` …). Edits: the IF-04 row moved to the top; IF-02 reworded; IF-03 deleted; IF-05 added.
Summary: 3 unchanged, 1 modified (low confidence), 1 added, 1 removed, 1 moved. Row 3 shows the label anchor: the rewording scores only 0.63, but the shared `IF-02` label pairs it.

| # | ID | Change | Method | Sim | Old text | New text | Expected | Ali's verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `REQ-F5589B6C8D` | unchanged (moved) | exact | 1.00 | The controller shall expose a REST status endpoint. | The controller shall expose a REST status endpoint. | correct |  |
| 2 | `REQ-5038D9A3C5` | unchanged | exact | 1.00 | The controller shall support OSDP v2 readers. | The controller shall support OSDP v2 readers. | correct |  |
| 3 | `REQ-3651981C75` | modified (low conf.) | anchored | 0.63 | The controller shall obtain its address by DHCP. | The controller shall obtain its IPv4 address via DHCP and fall back to a static address. | correct |  |
| 4 | `REQ-C92294DC69` | added | - | - | - | The controller shall support Power over Ethernet. | correct |  |
| 5 | `REQ-AAD0AB155B` | unchanged | exact | 1.00 | The controller shall report interface faults to the server. | The controller shall report interface faults to the server. | correct |  |
| 6 | `REQ-9222F5E03C` | removed | - | - | Reader cables must not exceed 100 m. | - | correct |  |

## Manual verdict summary (fill in)

| Pair | Rows | Ali: correct | Ali: incorrect | Notes |
|---|---|---|---|---|
| Door controller | 19 | | | |
| Campus parking | 14 | | | |
| Interface table | 6 | | | |
