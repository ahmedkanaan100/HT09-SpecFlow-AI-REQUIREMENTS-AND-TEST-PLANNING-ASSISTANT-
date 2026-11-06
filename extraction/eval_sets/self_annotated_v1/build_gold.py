"""Build the *.gold.json files for the self-annotated set from hand-written verbatim spans.

The spans below were written by hand from the documents, following the rules in docs/segmentation_eval.md
and docs/gold_set.json, BEFORE the extractor was run on these documents. This script only turns each
verbatim span into char offsets (searching forward in document order) and fails if a span is not found.

    python extraction/eval_sets/self_annotated_v1/build_gold.py
"""
import json
from pathlib import Path

HERE = Path(__file__).parent

# (kind, text, note): kind "R" = requirement, "N" = non-requirement (labelled trap). Document order.
ANNOTATIONS = {
    "library_srs.txt": [
        ("N", 'Conventions: the words "shall" and "must" mark mandatory requirements; "should" marks a desirable one.', "Defines the keywords: NOT a requirement"),
        ("R", "A member shall be able to borrow up to eight items at a time.", "Simple shall"),
        ("R", "The system shall record the due date of every loan, e.g. 21 days for books and 7 days for DVDs.", "'e.g.' must not end the sentence"),
        ("R", "The system shall send a reminder two days before the due date", "Compound (modal repeats after 'and'): first obligation"),
        ("R", "shall send an overdue notice on the day after it.", "Compound: second obligation"),
        ("R", "Members must not be able to borrow items while they owe more than 10.00 EUR in fines.", "Negative 'must not'; decimal number"),
        ("N", "Librarians will normally process returns at the front desk.", "'will' is not a requirement keyword"),
        ("R", "The system shall let a member reserve an item that is currently on loan", "Semicolon compound: first obligation"),
        ("R", "the system shall notify the member by email when the item is returned.", "Semicolon compound: second obligation"),
        ("R", "The system shall place reservations in a queue ordered by request time.", "Simple shall"),
        ("N", "Should members be able to reserve items from other branches?", "Question: NOT a requirement"),
        ("R", "The catalogue search should return results within 1.5 seconds\nfor a collection of 200,000 titles.", "'should'; wrapped over two lines; decimal and thousands separator"),
        ("R", "author", "Lead-in + list: item text only"),
        ("R", "publication year", "Lead-in + list: item text only"),
        ("R", "item type", "Lead-in + list: item text only"),
        ("N", "Rationale: staff should not have to train members on advanced search syntax.", "Rationale using 'should': informative, NOT a requirement"),
        ("R", "The system shall store member passwords only as salted hashes.", "Simple shall"),
        ("R", "The system shall delete the loan history of a member within 30 days of account closure (i.e. after the closing request is confirmed).", "'i.e.' inside parentheses must not end the sentence"),
        ("R", "Access to the administration console must require two-factor authentication.", "'must' with a non-system subject"),
    ],
    "clinic_srs.txt": [
        ("R", "The system shall allow patients to book an appointment up to 60 days in advance.", "Requirement ID prefix 'REQ-001:' excluded from the span"),
        ("R", "The system shall prevent double booking of a practitioner's time slot.", "ID prefix excluded"),
        ("R", "Patients should receive a confirmation SMS within 5 minutes of booking.", "'should'"),
        ("R", "The system must allow a patient to cancel an appointment no later than 24 hours before it starts.", "'must'"),
        ("N", "NOTE: Cancellation fees are out of scope for this release.", "Note, no modal"),
        ("R", "Each practitioner shall be able to block time slots for leave, training or administration.", "Single obligation with a list of nouns: do NOT split"),
        ("R", "The calendar shall display appointments in the clinic's local time zone", "Compound ', and it shall': first obligation"),
        ("R", "it shall show the patient's preferred language next to each booking.", "Compound: second obligation"),
        ("R", "The system shall ensure that practitioners who must approve a booking are notified immediately.", "'must' in a subordinate clause: ONE requirement"),
        ("N", "REQ-013 (deleted)", "Deleted ID placeholder"),
        ("R", "Medical notes shall be visible only to the treating practitioner and to clinic administrators.", "Single obligation"),
        ("R", "The system shall keep an audit log of every access to a patient record.", "Two sentences under one ID: first"),
        ("R", "The audit log must be retained for at least seven years.", "Two sentences under one ID: second"),
        ("R", "Exported reports must not contain patient names or dates of birth.", "Negative 'must not'"),
        ("R", "The scheduler shall be available 99.5% of the time, measured monthly, excluding planned maintenance announced at least 48 h in advance.", "Long availability requirement with decimals"),
        ("N", "The vendor will provide a status page.", "'will': NOT a requirement"),
    ],
    "thermostat.md": [
        ("N", "> **Note:** requirements marked *(stretch)* should be treated as nice-to-have.", "Markdown note using 'should': NOT a requirement"),
        ("R", "The thermostat shall hold the room temperature within ±0.5 °C of the set point.", "'*' bullet excluded; non-ASCII symbols"),
        ("R", "The thermostat shall switch the heating off when a window-open event is reported by a paired sensor.", "'*' bullet excluded"),
        ("R", "The user must be able to set a weekly schedule with at least four periods per day.", "'*' bullet excluded"),
        ("R", "Schedules should be editable from the mobile app *(stretch)*.", "Markdown emphasis kept as part of the verbatim span"),
        ("R", "The device shall reconnect to Wi-Fi automatically after a network outage.", "Numbered item: '1. ' excluded"),
        ("R", "Firmware updates must be signed", "Compound ', and the device must': first obligation"),
        ("R", "the device must reject an update whose signature is invalid.", "Compound: second obligation"),
        ("R", "The device shall continue to follow the last schedule while it is offline.", "Numbered item"),
        ("R", "The thermostat shall enter frost protection mode, keeping the room above 7 °C, if no schedule is set.", "Single obligation"),
        ("R", "If the internal temperature sensor fails, the thermostat must turn the heating off and display error code E3.", "Conditional; modal not repeated after 'and': do NOT split"),
        ("N", "Can the frost threshold be configured by installers?", "Question"),
        ("R", "The display should dim after 30 s without user input.", "'should'"),
        ("N", "Battery level will be shown on the home screen.", "'will'"),
    ],
    "drone_ops.txt": [
        ("N", 'Items that are merely planned are written with "will".', "Conventions sentence"),
        ("R", "The ground control software shall compute a route that avoids all\nno-fly zones loaded from the national register.", "Run-in heading 'Flight planning.' excluded; wrapped"),
        ("R", "Each route must keep a horizontal\ndistance of at least 50 m from schools and hospitals.", "Mid-paragraph sentence; wrapped"),
        ("R", "Operators should be able to\nadjust a route by dragging waypoints on the map.", "'should'; wrapped"),
        ("N", "The software will later support\nweather overlays.", "'will'"),
        ("R", "During flight the software shall display the drone's position, altitude\nand battery level, updated at least once per second.", "Run-in heading 'Monitoring.' excluded"),
        ("R", "If the battery falls below 20%,\nthe software shall order the drone to return to base", "Semicolon compound: first obligation"),
        ("R", "operators must confirm any\noverride of this order.", "Semicolon compound: second obligation"),
        ("R", "Telemetry shall be recorded for every flight and kept for 90\ndays.", "Single obligation; wrapped before the last word"),
        ("R", "Every incident must be reported to the safety officer within one hour.", "Run-in heading 'Incidents.' excluded"),
        ("N", "Should the\nregulator be informed automatically?", "Question starting with 'Should'"),
    ],
}


def main() -> None:
    for doc, items in ANNOTATIONS.items():
        text = (HERE / doc).read_text(encoding="utf-8-sig")
        pos, reqs, non = 0, [], []
        for kind, span, note in items:
            i = text.find(span, pos)
            if i < 0:
                raise SystemExit(f"{doc}: span not found after offset {pos}: {span!r}")
            pos = i + len(span)
            entry = {"text": span, "char_start": i, "char_end": pos, "note": note}
            if kind == "R":
                reqs.append({"gold_id": f"{Path(doc).stem[:3].upper()}{len(reqs) + 1:02d}", **entry})
            else:
                non.append(entry)
        gold = {
            "source_document": doc,
            "annotator": "Ali Aljasim (extraction owner), self-annotated before running the extractor",
            "expected_count": len(reqs),
            "requirements": reqs,
            "non_requirements": non,
        }
        out = HERE / f"{Path(doc).stem}.gold.json"
        out.write_text(json.dumps(gold, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{out.name}: {len(reqs)} requirements, {len(non)} labelled non-requirements")


if __name__ == "__main__":
    main()
