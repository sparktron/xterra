import pytest

from xw.export import _dedupe_marked
from xw.extract import _carry_over, _merge_retry, is_repeat
from xw.grounding import safety_values, unit_grounded, same_measures
from xw.schemas import Fact, Extraction


@pytest.mark.parametrize("a,b", [("40 in-lb","40 ft-lb"),("-40 psi","40 psi"),("4-8 mm","8-4 mm"),
                                ("remove","do not remove"),("front","rear"),("loosen","tighten")])
def test_distinct_instructions_retain_marks(a,b):
    prefix = "When servicing the upper retaining bracket on the passenger side "
    assert len(_dedupe_marked([(prefix+a,"t1",True),(prefix+b,"t2",False)])) == 2


@pytest.mark.parametrize("change", [dict(conditions=["rust"]),dict(topic="Axle"),dict(years=[2009]),
                                     dict(outcome={"status":"worked","duration":"months"}),
                                     dict(diagram_links=["https://x.example/a"])])
def test_repeated_fact_needs_same_context(change):
    a = Fact(category="repair", topic="Arm", kind="experience", summary="A repair worked",
             outcome={"status":"worked","duration":"days"})
    assert not is_repeat(Fact(**(a.model_dump() | change)), [a])


def test_retry_preserves_units_part_ids_and_distinct_jobs():
    a = Fact(category="repair", topic="Arm", steps=["first"], specs=[dict(item="bolt", value="40",unit="ft-lb")],
             parts=[dict(name="washer",part_number="AX-10")])
    b = Fact(category="repair", topic="Axle", steps=["first","second"],
             specs=[dict(item="bolt",value="40",unit="in-lb")],parts=[dict(name="washer",part_number="AX-20")])
    out = _merge_retry(Extraction(facts=[a]), Extraction(facts=[b]))
    assert {f.topic for f in out.facts} == {"Arm","Axle"}
    _carry_over(b,a)
    assert len(b.specs)==len(b.parts)==2


def test_volume_and_unrecognized_units():
    assert safety_values("Refill with 4.0 L of oil") == {("4.0","L")}
    assert not safety_values("VQ40DE 4.0 L engine")
    assert not unit_grounded("35","MPa","35 psi")
    assert not unit_grounded("35","widgets","35 widgets")
    assert not unit_grounded("-4","psi","4 psi")
    assert not unit_grounded("10-20","psi","20 psi front and 10 psi rear")
    assert not same_measures("10-20 psi","20-10 psi")
    assert not same_measures("-4 psi","4 psi")


def test_signed_unitless_and_inline_unknown_units():
    from xw.grounding import numbers_grounded, spec_value_grounded
    from xw.schemas import Spec
    assert not numbers_grounded("Adjust by -3", "Adjust by 3")
    assert not spec_value_grounded(Spec(item="load",value="35 xyz"), "35 psi")
    assert not same_measures("set 35 xyz","set 35 abc")


@pytest.mark.parametrize("unit", ["mph", "rpm", "F", "lbs", "miles", "degrees"])
def test_known_nonrepair_units_require_the_same_source_unit(unit):
    assert unit_grounded("35", unit, "35 "+unit)
    assert not unit_grounded("35", unit, "35 psi")


def test_explicit_fluid_despite_engine_name_and_sign_reversal():
    from xw.grounding import numbers_grounded
    assert safety_values("add 4.0 L engine oil") == {("4.0", "L")}
    assert safety_values("VQ40DE 4.0 L of oil") == {("4.0", "L")}
    assert not numbers_grounded("Set to 3", "Set to -3")
    assert not unit_grounded("10–20", "psi", "10 psi front and 20 psi rear")
    assert not unit_grounded("20-30", "", "20 front and 30 rear")
