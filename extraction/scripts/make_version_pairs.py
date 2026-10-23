#!/usr/bin/env python3
"""Generate the revised-document pairs (v1 -> v2) for the Week 7 version-diff spot check and tests.

    python scripts/make_version_pairs.py      # writes tests/fixtures/versions/<pair>/{v1, v2, expected.json}

Each pair has at least one unchanged, modified, added, removed and moved requirement. expected.json is the answer
key, written from the edits made here (not from the tool's output): one row per requirement with its old and new
normalized text, the expected change type, and `moved` where the edit moved it.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_samples  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "versions"
LEAD = "The system shall support the following alarm sources: "


# --------------------------------------------------------------------------- pair 1: door controller (PDF)
DOOR_V2 = [
    ("h1", "1 Introduction"),
    ("p", "This document specifies the door controller used in the building access system. "
          "Requirements use shall for mandatory behaviour and should for recommended behaviour."),
    ("h1", "2 Functional Requirements"),
    ("h2", "2.1 Access Control"),
    ("p", "The access controller shall energize the door-release relay within 300 ms of receiving a valid badge read event."),
    ("p", "The access controller shall log every badge read and shall reject badges that are not in the allow-list."),
    ("p", "The gateway shall forward events to the server, and the server must acknowledge them within 2 seconds."),
    ("p", "Note: the controller should be tested with the reference badge set."),
    ("h2", "2.2 Alarms"),
    ("p", "The system shall support the following alarm sources:"),
    ("li", "door forced open"),
    ("li", "door held open longer than 30 seconds"),
    ("li", "door left unlocked outside business hours"),
    ("p", "On an alarm the system shall: (a) sound the local buzzer; (b) notify the security desk and the building "
          "manager; and (c) record the event with a timestamp."),
    ("h1", "3 Non-Functional Requirements"),
    ("p", "The system shall encrypt all badge data in transit using TLS 1.2 or later."),
    ("p", "The dashboard shall load within 3 seconds of operator login."),
    ("p", "The controller must resume normal operation within 60 s after a power loss."),
    ("p", "The dashboard should display active alarms, e.g. door forced open, in red."),
    ("p", "The controller shall support signed firmware updates over the network."),
]
DOOR_KEY = [
    ("The access controller shall energize the door-release relay within 500 ms of receiving a valid badge read event.",
     "The access controller shall energize the door-release relay within 300 ms of receiving a valid badge read event.", "modified"),
    ("The access controller shall log every badge read.", "=", "unchanged"),
    ("The access controller shall reject badges that are not in the allow-list.", "=", "unchanged"),
    ("The gateway shall forward events to the server.", "=", "unchanged"),
    ("The server must acknowledge them within 2 seconds.", "=", "unchanged"),
    (LEAD + "door forced open.", "=", "unchanged"),
    (LEAD + "door held open longer than 30 seconds.", "=", "unchanged"),
    (LEAD + "tamper switch on the reader housing.", None, "removed"),
    (None, LEAD + "door left unlocked outside business hours.", "added"),
    ("On an alarm the system shall sound the local buzzer.", "=", "unchanged"),
    ("On an alarm the system shall notify the security desk.",
     "On an alarm the system shall notify the security desk and the building manager.", "modified"),
    ("On an alarm the system shall record the event with a timestamp.", "=", "unchanged"),
    ("The dashboard should display active alarms, e.g. door forced open, in red.", "=", "unchanged", True),
    ("The system shall encrypt all badge data in transit using TLS 1.2 or later.", "=", "unchanged"),
    ("The dashboard shall load quickly.", "The dashboard shall load within 3 seconds of operator login.", "modified"),
    ("The controller must resume normal operation within 60 s after a power loss.", "=", "unchanged"),
    ("It should keep the last 1000 events in non-volatile memory.", None, "removed"),
    (None, "The controller shall support signed firmware updates over the network.", "added"),
]


# --------------------------------------------------------------------------- pair 2: campus parking SRS (TXT)
PARKING_V2 = """\
SPECFLOW SAMPLE SOFTWARE REQUIREMENTS SPECIFICATION
Document: SRS-GOLD-01    Version: 2.0

1 Introduction
1.1 Purpose
This document describes the requirements for the Campus Parking Permit System (CPPS).
Note: In this document, "shall" denotes a mandatory requirement and "should" denotes a recommendation.

2 Functional Requirements
2.1 User Accounts
Users must be able to reset their password from the login page.
The system shall allow students to register using their university email address.
The system shall log all failed login attempts and shall lock the account after three consecutive failures.

2.2 Permits
The system shall generate a digital permit within 10 seconds of a successful payment; the system shall email a copy of the permit to the student.
The administrator should be able to export the list of active and expired permits
to a CSV or Excel file.
The system shall send a renewal reminder to the student 14 days before a permit expires.
The system will display a map of campus parking lots.

3 Non-Functional Requirements
3.1 Performance
The system shall respond to permit lookup requests within 2 seconds for 95% of requests.
The SYSTEM SHALL support at least 1000 concurrent users.

3.2 Usability
- The interface should be easy to use.
- All pages must meet WCAG 2.1 AA accessibility guidelines.

3.3 Security
All passwords shall be stored using a salted hash.

4 Shall Statements Summary
This section is intentionally left blank.
"""
PARKING_KEY = [
    ("The system shall allow students to register using their university email address.", "=", "unchanged"),
    ("The system shall log all failed login attempts.", "=", "unchanged"),
    ("The system shall lock the account after five consecutive failures.",
     "The system shall lock the account after three consecutive failures.", "modified"),
    ("Users must be able to reset their password from the login page.", "=", "unchanged", True),
    ("The system shall support permit payment by credit card and debit card.", None, "removed"),
    ("The system shall generate a digital permit within 10 seconds of a successful payment.", "=", "unchanged"),
    ("The system shall email a copy of the permit to the student.", "=", "unchanged"),
    ("The administrator should be able to export the list of active permits to a CSV file.",
     "The administrator should be able to export the list of active and expired permits to a CSV or Excel file.", "modified"),
    (None, "The system shall send a renewal reminder to the student 14 days before a permit expires.", "added"),
    ("The system shall respond to permit lookup requests within 2 seconds for 95% of requests.", "=", "unchanged"),
    ("The SYSTEM SHALL support at least 500 concurrent users.", "The SYSTEM SHALL support at least 1000 concurrent users.", "modified"),
    ("The interface should be easy to use.", "=", "unchanged"),
    ("All pages must meet WCAG 2.1 AA accessibility guidelines.", "=", "unchanged"),
    (None, "All passwords shall be stored using a salted hash.", "added"),
]


# --------------------------------------------------------------------------- pair 3: interface table (DOCX)
IF_V1 = [("IF-01", "The controller shall support OSDP v2 readers."),
         ("IF-02", "The controller shall obtain its address by DHCP."),
         ("IF-03", "Reader cables must not exceed 100 m."),
         ("IF-04", "The controller shall expose a REST status endpoint.")]
IF_V2 = [("IF-04", "The controller shall expose a REST status endpoint."),
         ("IF-01", "The controller shall support OSDP v2 readers."),
         ("IF-02", "The controller shall obtain its IPv4 address via DHCP and fall back to a static address."),
         ("IF-05", "The controller shall support Power over Ethernet.")]
IF_KEY = [
    ("The controller shall support OSDP v2 readers.", "=", "unchanged"),
    ("The controller shall obtain its address by DHCP.",
     "The controller shall obtain its IPv4 address via DHCP and fall back to a static address.", "modified"),
    ("Reader cables must not exceed 100 m.", None, "removed"),
    ("The controller shall expose a REST status endpoint.", "=", "unchanged", True),
    (None, "The controller shall support Power over Ethernet.", "added"),
    ("The controller shall report interface faults to the server.", "=", "unchanged"),
]


def interface_docx(path: Path, rows: list[tuple[str, str]], version: str) -> None:
    import docx
    d = docx.Document()
    d.add_heading("Controller Interface Specification", level=0)
    d.add_paragraph(f"Document: IF-SPEC-7    Version: {version}")
    d.add_heading("4 Interface Requirements", level=1)
    t = d.add_table(rows=len(rows) + 1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "ID", "Requirement"
    for r, (rid, txt) in enumerate(rows, start=1):
        t.cell(r, 0).text, t.cell(r, 1).text = rid, txt
    d.add_heading("5 Diagnostics", level=1)
    d.add_paragraph("The controller shall report interface faults to the server.")
    d.save(path)


def write_key(path: Path, rows: list[tuple], note: str) -> None:
    out = []
    for row in rows:
        old, new, change = row[:3]
        new = old if new == "=" else new
        r = {"old": old, "new": new, "change": change}
        if len(row) > 3:
            r["moved"] = row[3]
        out.append(r)
    path.write_text(json.dumps({"note": note, "rows": out}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    d = OUT / "door_controller"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "samples" / "door_controller_spec_v1.pdf", d / "door_controller_spec_v1.pdf")
    old = make_samples.CONTENT
    make_samples.CONTENT = DOOR_V2
    try:
        make_samples.make_pdf(d / "door_controller_spec_v2.pdf")
    finally:
        make_samples.CONTENT = old
    write_key(d / "expected.json", DOOR_KEY, "v1 = samples/door_controller_spec_v1.pdf. Edits: relay 500->300 ms; "
              "alarm source 'tamper switch' replaced by 'door left unlocked'; (b) notify also the building manager; "
              "dashboard display requirement moved from 2.2 to 3; 'load quickly' reworded; 'keep the last 1000 events' "
              "deleted; firmware-update requirement added.")

    d = OUT / "parking_srs"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO / "docs" / "sample_srs.txt", d / "parking_srs_v1.txt")
    (d / "parking_srs_v2.txt").write_text(PARKING_V2, encoding="utf-8", newline="\n")
    write_key(d / "expected.json", PARKING_KEY, "v1 = docs/sample_srs.txt. Edits: password reset moved to the top of "
              "2.1; lockout five->three failures; card payment deleted; export reworded; renewal reminder added; "
              "500->1000 users; new 3.3 Security with a salted-hash requirement.")

    d = OUT / "interface_table"
    d.mkdir(parents=True, exist_ok=True)
    interface_docx(d / "interface_spec_v1.docx", IF_V1, "1")
    interface_docx(d / "interface_spec_v2.docx", IF_V2, "2")
    write_key(d / "expected.json", IF_KEY, "Requirements table with an ID column. Edits: IF-04 row moved to the top; "
              "IF-02 reworded; IF-03 deleted; IF-05 added.")
    print(f"wrote {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
