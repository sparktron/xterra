"""Task 14: one factory comparison keyed on component, measure, variant, applicable year and evidence."""
import json
from pathlib import Path

import pytest

from xw import manual, spec_compare
from xw.known_facts import compare_pending, load_notes, note_entry
from xw.spec_compare import SpecKey

REPO = Path(__file__).resolve().parents[1]

PAGE = (
    "                         Capacity (Approximate)\n"
    "                       Metric        US measure       Imp measure\n"
    " Rear final drive oil   C200   1.6     3-3/8 pt         2-7/8 pt\n"
    "                        M226   2.01    4-1/4 pt         3-1/2 pt\n"
    " Engine oil             5.1            5-3/8 qt         4-1/2 qt\n"
    "                        4.8            5-1/8 qt         4-1/4 qt\n"
)


def axle(designation, value, unit="L"):
    return manual.ManualFact(component="Rear differential", variant=f"{designation}, approximate capacity",
                             measure="capacity", value=value, unit=unit, generation="second-gen",
                             year=2013, section="MA", page=13, status="text-verified")


def test_a_manual_value_from_a_neighbouring_table_row_is_not_grounded():
    assert manual.text_grounded(axle("C200", "1.6"), PAGE)
    assert manual.text_grounded(axle("M226", "2.01"), PAGE)
    assert manual.text_grounded(axle("M226", "4-1/4", "US pt"), PAGE)
    # Each number is on the page, in the C200 row or the engine-oil row, never in the M226 row.
    assert not manual.text_grounded(axle("M226", "1.6"), PAGE)
    assert not manual.text_grounded(axle("C200", "4-1/4", "US pt"), PAGE)


def test_differing_variants_and_uncovered_years_never_compare():
    store = [axle("C200", "1.6")]
    other = SpecKey("Rear differential", "capacity", "M226, approximate capacity", (2013,))
    assert spec_compare.compare(other, "2.01", "L", store) == ("not in manual", [])
    # A forum post naming R180 (not the manual's R180A) is not mapped to the R180A row.
    assert spec_compare.identify("R180 front differential capacity", "", "R180 front diff takes 0.85 L",
                                 (2013,), [], store) is None
    # Overlap with a covered year does not extend the manual's coverage to the other years.
    wider = SpecKey("Rear differential", "capacity", "C200, approximate capacity", (2012, 2013))
    assert spec_compare.compare(wider, "1.6", "L", store) == ("not in manual", [])


def test_overlapping_year_sets_of_one_application_are_a_dispute():
    c200 = ("Rear differential", "capacity", "C200, approximate capacity")
    m226 = ("Rear differential", "capacity", "M226, approximate capacity")
    values = {
        SpecKey(*c200, (2013,)): {("1.6", "L")},
        SpecKey(*c200, (2012, 2013)): {("2.01", "L")},
        SpecKey(*c200, (2008,)): {("1.4", "L")},
        SpecKey(*m226, (2013,)): {("2.01", "L")},
        SpecKey(*m226, (2009, 2010)): {("2.01", "L"), ("2.0", "L")},
    }
    assert spec_compare.disputed(values) == {
        SpecKey(*c200, (2013,)), SpecKey(*c200, (2012, 2013)),   # share 2013, values differ
        SpecKey(*m226, (2009, 2010)),                            # disagreement within one key
    }
    # Equivalent values in overlapping years agree.
    assert not spec_compare.disputed({SpecKey(*c200, (2013,)): {("1.6", "L")},
                                      SpecKey(*c200, (2012, 2013)): {("1.6", "L")}})


def oil(value="5-3/8"):
    return manual.ManualFact(component="Engine oil", variant="VQ40DE, drain and refill with filter change",
                             measure="capacity", value=value, unit="US qt", generation="second-gen",
                             year=2013, section="MA", page=13, status="text-verified")


def test_an_owner_measurement_is_never_compared_with_the_manual():
    report = {"topic": "Fluids and capacities", "item": "Oil capacity with filter I measured",
              "value": "5 3/8 qt", "url": "https://example.com/t", "keys": [[1, "spec:0"]]}
    [row] = compare_pending([report], {"engine": [oil()]}, {1: ([2013], ["VQ40DE"])})
    assert row["status"] == "insufficient evidence" and not row["manual"]
    assert spec_compare.owner_report("Lift height", "", "") is True


def test_pending_comparison_uses_the_shared_identification():
    report = {"topic": "Engine swaps", "item": "Oil capacity with filter", "value": "5 3/8 qt",
              "url": "https://example.com/t", "keys": [[1, "spec:0"], [2, "spec:0"]]}
    systems = {"engine": [oil()]}
    [row] = compare_pending([report], systems, {1: ([2013], ["VQ40DE"]), 2: ([2013], ["VQ40DE"])})
    assert row["status"] == "matches manual"
    # One report from a year the manual store does not cover leaves the comparison unproven.
    [row] = compare_pending([report], systems, {1: ([2013], ["VQ40DE"]), 2: ([2012], ["VQ40DE"])})
    assert row["status"] == "insufficient evidence"
    [row] = compare_pending([report], systems, {1: ([2013], ["VQ35DE"]), 2: ([2013], ["VQ40DE"])})
    assert row["status"] == "insufficient evidence"


def write_notes(root, entries):
    path = root / "facts/references/comparison-notes.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"notes": entries}), encoding="utf-8")


def test_a_review_note_lapses_when_its_pending_item_changes(tmp_path):
    item = {"topic": "Fluids", "item": "Fuel light trigger", "value": "3-4 gallons", "url": "https://example.com/t"}
    write_notes(tmp_path, [note_entry("pending", item, note="Estimates vary.", basis="Thread read 2026-12-11")])
    notes = load_notes(tmp_path)
    [row] = compare_pending([item | {"keys": []}], {}, {}, notes)
    assert row["detail"] == "Estimates vary."
    [row] = compare_pending([item | {"value": "5 gallons", "keys": []}], {}, {}, notes)
    assert row["detail"] == "No applicable factory specification has been mapped."


def test_a_note_without_a_basis_or_with_an_edited_input_is_refused(tmp_path):
    item = {"topic": "Fluids", "item": "Fuel light trigger", "value": "3-4 gallons", "url": "https://example.com/t"}
    entry = note_entry("pending", item, note="Estimates vary.", basis="Thread read 2026-12-11")
    write_notes(tmp_path, [entry | {"basis": ""}])
    with pytest.raises(ValueError, match="basis"):
        load_notes(tmp_path)
    write_notes(tmp_path, [entry | {"input": item | {"value": "9 gallons"}}])
    with pytest.raises(ValueError, match="input_sha256"):
        load_notes(tmp_path)


def sheet(root, cell):
    folder = root / "facts/references"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "xterra-torque-sheet.json").write_text(json.dumps({
        "url": "https://example.com/sheet", "modified_time": "2026-12-09",
        "tabs": [{"title": "Torque Settings", "gid": 1, "rows": [["Front Suspension:"], [], [], [], [cell]]}]
    }))
    (folder / "torque-diagram-review.json").write_text(json.dumps({
        "A5": [{"value": "99.6", "unit": "ft-lb", "citation": "2006 FSM FSU-5",
                "variant": "Front suspension; cam bolt 135 N·m", "status": "drawing — pending human review"}]
    }))


def test_a_reviewed_rounding_note_holds_only_for_the_cell_it_judged(tmp_path):
    from xw.torque_reference import cell_input, records, report

    sheet(tmp_path, "LCA Cam Bolt: 100 ft-lbs [FSU-5]")
    row = json.loads(report(tmp_path, {}, "generated")["torque-reference.json"])[0]
    # Without a recorded human note the two numbers are simply compared.
    assert row["diagram_candidates"][0]["comparison"] == "Potential discrepancy"
    [record] = records(json.loads((tmp_path / "facts/references/xterra-torque-sheet.json").read_text()))
    candidate = json.loads((tmp_path / "facts/references/torque-diagram-review.json").read_text())["A5"][0]
    write_notes(tmp_path, [note_entry("torque-cell", cell_input(record, candidate),
                                      comparison="Rounded match (135 N·m)",
                                      basis="2006 FSM FSU-5 states 135 N·m; 100 ft-lb is 135.6 N·m")])
    row = json.loads(report(tmp_path, {}, "generated")["torque-reference.json"])[0]
    assert row["diagram_candidates"][0]["comparison"] == "Rounded match (135 N·m)"
    assert row["diagram_candidates"][0]["basis"].startswith("2006 FSM FSU-5")
    sheet(tmp_path, "LCA Cam Bolt: 110 ft-lbs [FSU-5]")
    row = json.loads(report(tmp_path, {}, "generated")["torque-reference.json"])[0]
    assert row["diagram_candidates"][0]["comparison"] == "Potential discrepancy"


def test_spreadsheet_and_drawing_comparisons_stay_in_separate_fields(tmp_path):
    from xw.torque_reference import report

    sheet(tmp_path, "Engine Oil Drain Plug: 25 ft-lbs")
    drain = manual.ManualFact(component="Engine oil pan drain plug", variant="VQ40DE", measure="torque",
                              value="34.3", unit="N·m", generation="second-gen", year=2013, section="EM",
                              page=34, status="human-verified")
    folder = tmp_path / "facts/references"
    (folder / "torque-diagram-review.json").write_text(json.dumps({
        "A5": [{"value": "26", "unit": "ft-lb", "citation": "2006 FSM EM-30", "variant": "drain plug",
                "status": "drawing — pending human review"}]}))
    row = json.loads(report(tmp_path, {"engine": [drain]}, "generated")["torque-reference.json"])[0]
    assert row["factory_comparison"].startswith("Candidate numeric agreement")
    assert row["drawing_comparison"].startswith("Potential discrepancy")
    assert row["manual"][0]["citation"] == "2013 FSM EM-34"
    assert row["diagram_candidates"][0]["citation"] == "2006 FSM EM-30"


def test_the_repository_store_keeps_all_nineteen_checked_entries():
    store = manual.load_store(REPO)
    facts = [f for group in store.values() for f in group]
    assert len(facts) == 19
    assert sum(f.status == "text-verified" for f in facts) == 16
    assert sum(f.status == "human-verified" for f in facts) == 3
    # The committed notes file parses, and each note pins the input it judged.
    notes = load_notes(REPO)
    assert notes and all(len(key) == 64 for key in notes)


def transfer_fluid(**over):
    return manual.ManualFact(**{"component": "Transfer case", "variant": "TX15B", "measure": "fluid-type",
                                "value": "Genuine NISSAN Matic D ATF", "unit": "", "generation": "second-gen",
                                "year": 2013, "section": "MA", "page": 13, "status": "text-verified"} | over)


def test_a_transfer_case_fluid_of_another_family_than_the_factorys_is_found():
    """PR 33 review: one write-up fills the transfer case with gear oil; the factory fills it with ATF."""
    store, title = [transfer_fluid()], "Transfer case fluid change"
    differs = lambda text, subject="": spec_compare.fluid_differs(text, subject, store)
    assert differs("Refill the transfer case with synthetic 75W-85 GL-5 gear oil") == store
    assert differs("Fluid Type (Synthetic 75W-85 GL-5 Gear Oil)", title) == store
    # the same family, no family, another component, a warning against gear oil, or both families: no finding
    assert not differs("Fill the transfer case with Mobil 1 Synthetic ATF")
    assert not differs("Fill the transfer case to the bottom of the hole")
    assert not differs("Fill the rear differential with GL-5 gear oil", "Transfer case and differential fluids")
    assert not differs("Fill with GL-5 gear oil", "Fluids and capacities")
    assert not differs("Do not fill the transfer case with gear oil")
    assert not differs("Fill the transfer case with ATF; it is not gear oil")
    assert not spec_compare.fluid_differs("Fill the transfer case with gear oil", "", [])
    assert not spec_compare.fluid_differs("Fill the transfer case with gear oil", "",
                                          [transfer_fluid(measure="capacity", value="2-1/8", unit="US qt")])
