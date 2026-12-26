import pytest

from xw.grounding import (dtc_grounded, grounded_terms, ground_fact, has_long_overlap, link_address, link_grounded,
                          number_tokens,
                          part_grounded, spec_grounded, spec_value_grounded)
from xw.schemas import Fact, Part, Spec

TEXT = "Torque the pivot bolts to 83 ft-lb. Drain 1,000 ml and refill 7,5 l. New arm 54500-EA000. Code P0340 returned. [image: https://x.invalid/a.png]"


def test_number_tokens_normalise():
    assert number_tokens("83 ft-lb (113 N·m)") == ["83", "113"]
    assert number_tokens("1,000 ml") == ["1000"]
    assert number_tokens("7,5 l") == ["7.5"]


def test_spec_grounded_true_and_false():
    assert spec_grounded("83 ft-lb", "", TEXT)
    assert spec_grounded("1000 ml", "", TEXT)
    assert spec_grounded("7.5", "l", TEXT)
    assert not spec_grounded("85 ft-lb", "", TEXT)      # invented number
    assert not spec_grounded("113 N·m", "", TEXT)       # converted unit the text never states
    assert not spec_grounded("torque", "", TEXT)        # no number at all


def test_spec_grounded_needs_whole_number():
    assert not spec_grounded("8 ft-lb", "", "tighten to 83 ft-lb")
    assert not spec_grounded("3", "", "tighten to 3.5 turns")


def test_part_dtc_link():
    assert part_grounded("54500 EA000", TEXT)
    assert not part_grounded("54501-EA000", TEXT)
    assert not part_grounded("12", TEXT)
    assert dtc_grounded("p0340", TEXT) and not dtc_grounded("P0341", TEXT)
    assert link_grounded("https://x.invalid/a.png", TEXT) and not link_grounded("https://x.invalid/b.png", TEXT)


def test_an_image_marker_is_read_as_the_address_inside_it():
    """The parser writes a post's images as `[image: URL]` and the model often returns the whole marker: 239 links the
    verifier supported were withheld on 2026-12-22 because the marker itself is not an address."""
    assert link_address("[image: https://x.invalid/a.png]") == "https://x.invalid/a.png"
    assert link_address(" [image:https://x.invalid/a.png ] ") == "https://x.invalid/a.png"
    for other in ("https://x.invalid/a.png", "[image: URL]", "[image: Mufflers for details]", "[image: javascript:bad]",
                  "see [image: https://x.invalid/a.png]", "[image: https://x.invalid/a.png] and more",
                  "page EC-91 of the manual", "https://x invalid/a.png",
                  "[image: https://x.invalid/a.png https://x.invalid/b.png]"):
        assert link_address(other) == other


def test_an_image_address_with_a_space_is_grounded_only_as_a_whole_marker_and_publishes_encoded():
    """Old photo hosts put album names in the address. 25 links the verifier confirmed were withheld because the check
    ended every address at a space; a raw space would also break the published link, so the space becomes %20."""
    text = "Wiring: [image: https://x.invalid/switch install/a b.png] and see https://x.invalid/plain c.png for more"
    encoded = "https://x.invalid/switch%20install/a%20b.png"
    assert link_address("https://x.invalid/switch install/a b.png") == encoded
    assert link_address("[image: https://x.invalid/switch install/a b.png]") == encoded
    links = ["https://x.invalid/switch install/a b.png", "[image: https://x.invalid/switch install/a b.png]", encoded,
             "https://x.invalid/switch", "https://x.invalid/switch install/a", "https://x.invalid/switch install/a c.png",
             "https://x.invalid/switch install/a b.png?big", "https://x.invalid/switchinstall/ab.png",
             "https://x.invalid/plain c.png"]      # outside a marker nothing says where a spaced address ends
    fact = Fact(topic="t", category="repair", diagram_links=links)
    assert ground_fact(fact, text)["diagrams"] == [True] * 3 + [False] * 6
    assert not link_grounded(links[0], text)       # `qa` refuses a published address that still holds a raw space
    assert link_grounded("https://x.invalid/plain", text)
    annotation = "https://x.invalid/a.png (the good one)"
    assert not link_grounded(link_address(annotation), annotation)
    two = "[image: https://x.invalid/a.png https://x.invalid/b.png]"
    assert not link_grounded("https://x.invalid/a.png%20https://x.invalid/b.png", two)


def test_an_image_address_with_a_parenthesis_is_grounded_only_as_a_whole_marker():
    """Three links the verifier confirmed were withheld because the check ended every address at a parenthesis. A marker's
    brackets show where its address ends; in prose a parenthesis may belong to the sentence, so nothing changes there."""
    text = ("[image: https://x.invalid/$(KG,!os~~60_35.JPG] [image: https://x.invalid/s/T2)!,Gf.JPG] "
            "[image: https://x.invalid/t.html?f=(3=SE;4=5AT)/] (see https://x.invalid/plain) https://x.invalid/list+(o2)+x")
    whole = ["https://x.invalid/$(KG,!os~~60_35.JPG", "https://x.invalid/s/T2)!,Gf.JPG", "https://x.invalid/t.html?f=(3=SE;4=5AT)/"]
    wrong = ["https://x.invalid/$", "https://x.invalid/s/T2", "https://x.invalid/t.html?f=", "https://x.invalid/$(KG",
             "https://x.invalid/t.html?f=(3=SE;4=5AT)", "https://x.invalid/$(KG,!os~~60_36.JPG", "https://x.invalid/$KG,!os~~60_35.JPG",
             "https://x.invalid/list+(o2)+x", "https://x.invalid/plain)", "https://x.invalid/s/T2)!,Gf.JPG]"]
    links = whole + [f"[image: {u}]" for u in whole] + wrong
    fact = Fact(topic="t", category="repair", diagram_links=links)
    assert ground_fact(fact, text)["diagrams"] == [True] * 6 + [False] * len(wrong)
    assert link_grounded("https://x.invalid/plain", text)
    assert not link_grounded("https://x(y).invalid/a.png", "[image: https://x(y).invalid/a.png]")   # not a host name


@pytest.mark.parametrize("address", [
    "https://x.invalid/my album/photo(1).png",
    "https://x.invalid/a (broken.png",
    "https://x.invalid/a b).png",
    "https://x.invalid?photo=(front)",
])
@pytest.mark.parametrize("padding", ["", " ", "  "])
def test_combined_image_address_requires_the_complete_marker(address, padding):
    encoded = address.replace(" ", "%20")
    text = f"[image:{padding}{address}{padding}]"
    for candidate in (address, text, encoded):
        assert link_address(candidate) == encoded
        assert link_grounded(link_address(candidate), text)
    truncated = address.split(" ")[0].split("(")[0].split(")")[0]
    assert not link_grounded(truncated, text)
    assert not link_grounded(encoded, f"In prose: {address}")
    assert link_grounded(truncated, f"In prose: {address}")
    # A separate, legitimate occurrence of the shorter URL is still evidence.
    assert link_grounded(truncated, f"{text} See {truncated} for more.")


@pytest.mark.parametrize("marker", [
    "[image: https://x.invalid/a.png https://y.invalid/b.png]",
    "[image: https://x.invalid/a.png HTTPS://y.invalid/b.png]",
    "[image: https://x.invalid/a.png HtTp://y.invalid/b.png]",
    "[image: https://x.invalid/a.png ftp://y.invalid/b.png]",
    "[image: https://x.invalid/a.png //y.invalid/b.png]",
    "[image: \nhttps://x.invalid/a.png https://y.invalid/b.png]",
    "[image: https://x.invalid/a.png [extra] https://y.invalid/b.png]",
    "[image: https://x.invalid/a.png\t https://y.invalid/b.png]",
    "[image: https://x.invalid/a.png \"remark\"]",
])
def test_invalid_marker_cannot_supply_prose_fragments(marker):
    assert link_address(marker) == marker
    for url in ("https://x.invalid/a.png", "https://y.invalid/b.png",
                "https://x.invalid/a.png%20HTTPS://y.invalid/b.png"):
        assert not link_grounded(url, marker)
    separate = "https://z.invalid/okay.png"
    assert link_grounded(separate, marker + "\nSee " + separate)


def test_unclosed_marker_masks_ambiguous_text():
    before = "https://z.invalid/before.png"
    text = f"{before} [image: https://x.invalid/a.png\nhttps://y.invalid/b.png"
    assert link_grounded(before, text)
    assert not link_grounded("https://x.invalid/a.png", text)
    assert not link_grounded("https://y.invalid/b.png", text)


def test_parser_image_with_combined_punctuation_grounds_as_whole():
    from bs4 import BeautifulSoup
    from xw.parse.base import html_to_text

    node = BeautifulSoup('<div><img src="https://x.invalid/my album/photo(1).png"></div>', "lxml").div
    text = html_to_text(node, "https://forum.invalid/thread")
    assert "[image: https://x.invalid/my album/photo(1).png]" in text
    assert link_grounded("https://x.invalid/my%20album/photo(1).png", text)
    assert not link_grounded("https://x.invalid/my", text)


def test_a_marked_image_link_still_needs_its_address_in_the_source():
    links = ["[image: https://x.invalid/a.png]", "https://x.invalid/a.png",
             "[image: https://x.invalid/b.png]", "[image: https://x.invalid/a.pn]", "[image: https://x.invalid/a.png?big]",
             "[image: URL]", "see [image: https://x.invalid/a.png]"]
    fact = Fact(topic="t", category="repair", diagram_links=links)
    assert ground_fact(fact, TEXT)["diagrams"] == [True, True, False, False, False, False, False]
    assert not link_grounded(links[0], TEXT)   # what publishes, and what `qa` re-checks, is the address alone


def test_a_value_needs_to_be_in_the_source_not_the_models_quote():
    """Decided 2026-10-16: only the value needs to be correct. 39 specs and 10 part numbers whose value (with its unit)
    is in the source were dropped because the model left `evidence` empty or paraphrased it; what makes a value wrong is
    a number, unit or part number the source does not state, and those are still refused."""
    for ev in ("", "the pivot bolts take 83 foot-pounds", "Torque the pivot bolts to 83 ft-lb"):
        assert spec_value_grounded(Spec(item="Pivot bolt torque", value="83", unit="ft-lb", evidence=ev), TEXT)
    assert not spec_value_grounded(Spec(item="Pivot bolt torque", value="85", unit="ft-lb",
                                        evidence="Torque the pivot bolts to 83 ft-lb"), TEXT)          # invented number
    assert not spec_value_grounded(Spec(item="Pivot bolt torque", value="83", unit="in-lb"), TEXT)      # wrong unit
    assert not spec_value_grounded(Spec(item="Fuse size", value="various"), TEXT)                       # not a value
    assert not spec_value_grounded(Spec(item="Pivot bolt torque", value="113", unit="N·m"), TEXT)       # converted


def test_grounded_terms():
    assert grounded_terms(["Off-Road", "SE"], "My 2008 Xterra Off-Road needs arms") == ["Off-Road"]


def test_grounded_terms_use_word_boundaries():
    assert grounded_terms(["SE", "LE"], "please raise the table") == []
    assert grounded_terms(["SE"], "the SE trim") == ["SE"]


def test_long_overlap():
    src = "loosen the lug nuts raise the front and support it on jack stands before you remove the lower ball joint nut today"
    assert has_long_overlap("Loosen the lug nuts, raise the front and support it on jack stands before you remove", src)
    assert not has_long_overlap("Lift the truck safely and take off the wheels", src)
    assert not has_long_overlap("too short to flag", src)


def test_ground_fact_alignment_checks_values_not_quotes():
    fact = Fact(
        category="repair", topic="Control arms", title="t", summary="s",
        parts=[Part(name="arm", part_number="54500-EA000", evidence="New arm 54500-EA000"),
               Part(name="bogus", part_number="99999-ZZ999", evidence="part 99999-ZZ999"),
               Part(name="no evidence", part_number="54500-EA000"),
               Part(name="bolt")],
        specs=[Spec(item="pivot bolt", value="83 ft-lb", evidence="Torque the pivot bolts to 83 ft-lb"),
               Spec(item="invented", value="120 ft-lb", evidence="Torque to 120 ft-lb"),
               Spec(item="no evidence", value="83 ft-lb"),
               Spec(item="evidence without the number", value="83 ft-lb", evidence="Torque the pivot bolts")],
    )
    g = ground_fact(fact, TEXT)
    assert g["parts"] == [True, False, True, True]    # the part number is what must be in the source; no part number -> nothing to check
    assert g["specs"] == [True, False, True, True]    # 120 ft-lb is invented; a missing or partial quote no longer matters


def test_unit_must_match_the_source():
    from xw.grounding import unit_grounded
    assert unit_grounded("80", "ft-lb", "torque to 80 ft lbs") and unit_grounded("80-90", "ft-lb", "80 to 90 foot pounds")
    assert not unit_grounded("80", "ft-lb", "torque to 80 in-lbs")                 # 12x error: inch-pounds
    assert not unit_grounded("80", "ft-lb", "torque to 80 Nm")
    assert not unit_grounded("83", "ft-lb", "torque to 83")                        # unit the source never states
    assert unit_grounded("9", "N·m", "9 Nm (80 in-lb)") and not unit_grounded("9", "in-lb", "9 Nm (80 in-lb)")
    assert unit_grounded("83", "", "83 Nm")                                        # no unit claimed, nothing to check
    s = Spec(item="Pivot bolt", value="80", unit="ft-lb", evidence="tighten the pivot bolt to 80 in-lbs")
    assert not spec_value_grounded(s, "Then tighten the pivot bolt to 80 in-lbs and lower it.")


def test_units_attach_only_to_adjacent_numbers():
    from xw.grounding import numbers_grounded, safety_values
    assert safety_values("Remove the 2 sway bar bolts") == set()
    assert safety_values("the 4.0L engine") == set()                               # displacement, not a capacity
    assert safety_values("Use a 16 oz hammer") == set()                            # weight ounces, not fluid
    assert safety_values("6.1 US fl oz of oil, 4 fluid ounces") == {("6.1", "fl oz"), ("4", "fl oz")}
    assert safety_values("2.75 qt (2.6 L), 35psi, ft-lbs: 80") == {("2.75", "qt"), ("2.6", "L"), ("35", "psi"), ("80", "ft-lb")}
    assert numbers_grounded("Remove the 2 bolts", "remove the two bolts") and not numbers_grounded("Use a 21mm socket", "a 19mm socket")


def test_a_swap_engine_name_or_a_part_called_bar_is_not_a_safety_value():
    # live, first-gen export 2026-10-21: qa refused a page titled "Engine dimensions (Ford 4.6L)" as an unmarked 4.6 L
    # capacity, and a bumper part "Main frame bar: 42" 3x2 steel" as a 42 bar pressure; neither is a fluid or a pressure
    from xw.grounding import safety_values
    for text in ("# Engine dimensions (Ford 4.6L)", "Chevy 6.0L V8, LS", "a 5.3L V8 swap", "Engine displacement: 2.8L",
                 '- Main frame bar: 42" 3x2 steel, 1/4" wall',
                 "https://www.xterranation.org/index.php?threads/how-to-reinstate-rear-sway-bar.11547/"):
        assert safety_values(text) == set(), text
    # a real volume or pressure stays one, whatever engine is near it
    assert safety_values("Ford says drain and refill 4.6L of oil") == {("4.6", "L")}
    assert safety_values("V8 engine oil: 5.7 L, tires at 2.1 bar") == {("5.7", "L"), ("2.1", "bar")}


def test_dedupe_keeps_disagreeing_numbers_apart():
    from xw.export import _dedupe
    merged = _dedupe([("Replace the 15 amp fuse under the dash", "t1"), ("Replace the 20 amp fuse under the dash", "t2"),
                      ("Replace the 15 amp fuse under the dash.", "t3")])
    assert merged == [("Replace the 15 amp fuse under the dash", ["t1", "t3"]), ("Replace the 20 amp fuse under the dash", ["t2"])]


def test_grounded_years_ignores_post_header_dates_and_author_names():
    from xw.grounding import grounded_years

    text = ("THREAD: 2003 Xterra lower arms\n\n### Post 1 by xterra2004 (2013-05-01)\nDid the arms on my truck last week.\n\n"
            "### Post 2 by b (2013-05-02) (part)\nSame job on a 2002, the bolts were seized.")
    assert grounded_years([2003, 2002, 2013, 2004], text) == [2003, 2002]   # title and body count; header dates and names do not
    assert grounded_years([2013], "Bought it in 2013.") == [2013]          # a year in the post text is still a year


def test_only_factory_trim_names_count_as_trims():
    from xw.grounding import canonical_trim, factory_trims
    stored = ["Matic S", "Silver", "Xterra", "Pro-4x", "OR", "or", "4x4", "X", "M226", "Off Road", "Desert Runner", "2003"]
    assert factory_trims(stored) == ["Pro-4x", "OR", "X", "Off Road", "Desert Runner"]   # the source's spelling is kept
    assert [canonical_trim(t) for t in factory_trims(stored)] == ["PRO-4X", "Off-Road", "X", "Off-Road", "Desert Runner"]


def test_years_and_year_ranges_filed_as_trims_are_kept_only_when_the_source_states_them():
    from xw.grounding import sort_applicability
    from xw.schemas import Fact
    def sorted_years(trims, text, years=()):
        out = sort_applicability(Fact(category="repair", topic="T", years=list(years), trims=trims), text)
        assert out["trims"] == [t for t in trims if t == "SE"]
        return out["years"], out["year_ranges"]
    assert sorted_years(["2003", "SE"], "In my 2003 SE", [2002]) == ([2003], [])
    assert sorted_years(["pre 07"], "a TSB for pre 07 trucks") == ([], ["pre 07"])
    assert sorted_years(["09+", "02-04"], "09+ Xterras, and the 02-04's") == ([], ["09+", "02-04"])
    # not stated, stated only in a post's header or inside a longer date, or not a year at all
    assert sorted_years(["09+", "2013"], "### Post 1 by 09+ (2013-01-23)\nMine is fine") == ([], [])
    assert sorted_years(["02-04"], "bought 2013-02-04") == ([], [])
    assert sorted_years(["55", "285/75", "04-02", "K&N"], "55 285/75 04-02 K&N") == ([], [])
