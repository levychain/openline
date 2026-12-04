"""Checks on the bundled US/Canada block table itself."""

import pytest

from openline.checker import Checker
from openline.nanp import validate_file


@pytest.fixture(scope="module")
def bundled():
    from importlib import resources
    with resources.as_file(resources.files("openline.data").joinpath("nanp_blocks.txt.gz")) as p:
        return validate_file(str(p))


def test_bundled_table_is_complete(bundled):
    info = bundled.info()
    assert info["prefixes"] > 150_000
    assert info["companies"] > 2_000
    assert info["built"] and info["source"]
    states = set(bundled.regions.values())
    for must in ("NY", "CA", "TX", "FL", "AK", "HI", "DC", "PR", "ON", "QC", "BC", "AB"):
        assert must in states, must


def test_header_records_the_official_cross_checks(bundled):
    assert "have the official code holder" in bundled.meta["nanpa_check"]
    assert "have the official code holder" in bundled.meta["cnac_check"]
    for key in ("nanpa_check", "cnac_check"):
        rate = float(bundled.meta[key].split("compared; ")[1].split(" ")[0])
        assert rate > 0.97, (key, rate)


def test_every_block_points_at_a_known_company(bundled):
    for key, entry in bundled.prefixes.items():
        for ocn in entry.split(","):
            assert ocn == "" or ocn in bundled.ocns, (key, ocn)
        assert entry.count(",") in (0, 9), key


def test_company_types_are_the_known_set(bundled):
    kinds = {t for t, _ in bundled.ocns.values()}
    assert {"I", "C", "W"} <= kinds
    share = sum(1 for t, _ in bundled.ocns.values() if t in "ICW") / len(bundled.ocns)
    assert share > 0.98


@pytest.mark.parametrize("number,kind", [
    ("+12024561111", "landline"),      # White House switchboard: Verizon DC, the incumbent
    ("+12127365000", "landline"),      # Hotel Pennsylvania's PEnnsylvania 6-5000: Verizon New York
    ("+16135550100", "invalid"),       # 555-01XX is reserved for fiction; no carrier holds it
])
def test_known_numbers(bundled, number, kind):
    r = Checker("US", table=bundled).check(number)
    if kind == "invalid" and (bundled.age_days() or 0) > 60:
        assert r.type == "unknown"
    else:
        assert r.type == kind, r
