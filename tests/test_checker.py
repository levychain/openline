import datetime as dt

import phonenumbers
import pytest
from phonenumbers import PhoneNumberType as T

from conftest import make_table
from openline import TYPES, check, check_many
from openline.checker import Checker, clean_cell

# ---------------------------------------------------------------- formats

UK_MOBILE = "+447911123456"
UK_LAND = "+442079460958"


@pytest.mark.parametrize("raw,region,e164", [
    ("+447911123456", None, UK_MOBILE),
    ("+44 7911 123456", "US", UK_MOBILE),
    ("+44 (0) 7911 123456", "US", UK_MOBILE),
    ("+44-7911-123-456", "US", UK_MOBILE),
    ("+44.7911.123.456", "US", UK_MOBILE),
    ("07911 123456", "GB", UK_MOBILE),
    ("07911-123456", "gb", UK_MOBILE),
    ("0044 7911 123456", "US", UK_MOBILE),
    ("00447911123456", "US", UK_MOBILE),
    ("011 44 7911 123456", "US", UK_MOBILE),
    ("011 44 7911 123456", "GB", UK_MOBILE),
    ("0044 7911 123456", None, UK_MOBILE),
    ("447911123456", "US", UK_MOBILE),
    ("  +44 7911 123456  ", "US", UK_MOBILE),
    ("'+447911123456", "US", UK_MOBILE),
    ('="+447911123456"', "US", UK_MOBILE),
    ("tel:+44-7911-123456", "US", UK_MOBILE),
    ("(020) 7946 0958", "GB", UK_LAND),
    ("020 7946 0958", "GB", UK_LAND),
    ("+44 20 7946 0958", None, UK_LAND),
    ("030 123456", "DE", "+4930123456"),
    ("0151 23456789", "DE", "+4915123456789"),
    ("0412 345 678", "AU", "+61412345678"),
    ("(02) 9374 4000", "AU", "+61293744000"),
    ("06 12 34 56 78", "FR", "+33612345678"),
    ("01 42 68 53 00", "FR", "+33142685300"),
    ("090-1234-5678", "JP", "+819012345678"),
    ("03-1234-5678", "JP", "+81312345678"),
    ("98765 43210", "IN", "+919876543210"),
    ("(11) 91234-5678", "BR", "+5511912345678"),
    ("082 123 4567", "ZA", "+27821234567"),
    ("050-234-5678", "IL", "+972502345678"),
    ("03-123-4567", "IL", "+97231234567"),
    ("612 345 678", "ES", "+34612345678"),
    ("347 123 4567", "IT", "+393471234567"),
    ("06 1234 5678", "IT", "+390612345678"),
    ("21 234 5678", "NZ", "+64212345678"),
    ("8 (912) 345-67-89", "RU", "+79123456789"),
    ("(907) 202-1234", "US", "+19072021234"),
    ("907.202.1234", "US", "+19072021234"),
    ("907 202 1234", "US", "+19072021234"),
    ("1-907-202-1234", "US", "+19072021234"),
    ("19072021234", "US", "+19072021234"),
    ("+1 (907) 202-1234", None, "+19072021234"),
    ("001 907 202 1234", "GB", "+19072021234"),
    ("9072021234", "CA", "+19072021234"),
    ("12127365000.0", "US", "+12127365000"),
    ("1.9072021234E+10", "US", "+19072021234"),
    ("1.9072021234e10", "US", "+19072021234"),
    ("9.072021234E+09", "US", "+19072021234"),
    (19072021234, "US", "+19072021234"),
    (9072021234.0, "US", "+19072021234"),
])
def test_formats_normalise(checker, raw, region, e164):
    r = Checker(region, table=checker.table).check(raw)
    assert r.valid, r
    assert r.e164 == e164


@pytest.mark.parametrize("raw,ext", [
    ("(907) 202-1234 x12", "12"),
    ("907-202-1234 ext. 345", "345"),
    ("+1 907 202 1234;ext=9", "9"),
    ("907-202-1234 #77", "77"),
    ("0044 20 7946 0958 x5", "5"),
])
def test_extensions_are_kept(checker, raw, ext):
    r = checker.check(raw)
    assert r.valid and r.extension == ext
    assert "x" not in r.e164 and r.e164.startswith("+")


@pytest.mark.parametrize("raw,reason", [
    ("", "empty"),
    ("   ", "empty"),
    (None, "empty"),
    ("''", "empty"),
    ("banana", "not_a_number"),
    ("N/A", "not_a_number"),
    ("-", "not_a_number"),
    ("call me", "not_a_number"),
    ("jane@example.com", "not_a_number"),
    ("12", "too_short"),
    ("123", "too_short"),
    ("+1 212 555 01", "too_short"),
    ("+1 212 555 0123 4567 8901", "too_long"),
    ("+999 123 456 789", "invalid_country_code"),
    ("1.21E+10", "excel_scientific_notation_lost_digits"),
    ("1.21256E+10", "excel_scientific_notation_lost_digits"),
    ("4.47911E+11", "excel_scientific_notation_lost_digits"),
    ("+1 200 555 0123", "not_in_numbering_plan"),
    ("+44 1234", "not_in_numbering_plan"),
    ("#REF!", "not_a_number"),
    ("NULL", "not_a_number"),
])
def test_garbage_is_invalid_with_a_reason(checker, raw, reason):
    r = checker.check(raw)
    assert (r.valid, r.type, r.e164) == (False, "invalid", None)
    assert r.reason == reason
    assert r.source == "libphonenumber"


def test_no_country_code_and_no_region():
    r = Checker(None).check("07911 123456")
    assert r.type == "invalid" and r.reason == "missing_country_code"


def test_missing_plus_is_flagged(checker):
    r = checker.check("447911123456")
    assert r.type == "mobile" and r.reason.endswith("assumed_missing_plus")


def test_default_region_wins_over_missing_plus_guess(checker):
    # 10 digits that are a valid US number must stay a US number.
    assert checker.check("9072021234").country == "US"


def test_clean_cell_keeps_full_precision():
    assert clean_cell("1.9072021234E+10") == ("19072021234", None)
    assert clean_cell("1.9072E+10")[1] == "excel_scientific_notation_lost_digits"
    assert clean_cell("2.0E+10")[1] == "excel_scientific_notation_lost_digits"


# ---------------------------------------------------------------- every type, rest of the world

@pytest.mark.parametrize("raw,kind,reason", [
    ("+447911123456", "mobile", "mobile_range"),
    ("+442079460958", "landline", "landline_range"),
    ("+33970123456", "voip", "voip_range"),
    ("+445612345678", "voip", "voip_range"),
    ("+448001234567", "toll_free", "toll_free_range"),
    ("+18005550199", "toll_free", "toll_free_range"),
    ("+449098790000", "premium", "premium_range"),
    ("+19005550199", "premium", "premium_range"),
    ("+9721700123456", "premium", "shared_cost_range"),
    ("+447012345678", "unknown", "personal_number_range"),
    ("+15005550199", "unknown", "personal_number_range"),
    ("+447640123456", "unknown", "pager_range"),
    ("+445512345678", "unknown", "company_number_range"),
    ("+525512345678", "unknown", "country_mixes_mobile_and_landline_ranges"),
    ("+4915123456789", "mobile", "mobile_range"),
    ("+4930123456", "landline", "landline_range"),
    ("+61412345678", "mobile", "mobile_range"),
    ("+61293744000", "landline", "landline_range"),
    ("+972502345678", "mobile", "mobile_range"),
    ("+97231234567", "landline", "landline_range"),
    ("+18765551234", "mobile", "mobile_range"),
])
def test_range_types(checker, raw, kind, reason):
    r = checker.check(raw)
    assert (r.type, r.reason, r.source) == (kind, reason, "libphonenumber")
    assert r.valid
    assert r.type in TYPES
    assert (r.confidence == 0) == (kind == "unknown")
    assert r.confidence < 1


def test_every_libphonenumber_type_is_mapped(checker):
    """Example numbers for every region and type: nothing crashes, and the mapping holds."""
    expect = {T.MOBILE: "mobile", T.FIXED_LINE: "landline", T.VOIP: "voip", T.TOLL_FREE: "toll_free",
              T.PREMIUM_RATE: "premium", T.SHARED_COST: "premium"}
    seen = set()
    for region in phonenumbers.SUPPORTED_REGIONS:
        for t, kind in expect.items():
            num = phonenumbers.example_number_for_type(region, t)
            if num is None or phonenumbers.number_type(num) != t:
                continue
            r = checker.check(phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164))
            assert r.type == kind, (region, t, r)
            seen.add(kind)
    assert seen == {"mobile", "landline", "voip", "toll_free", "premium"}


def test_carrier_from_libphonenumber(checker):
    assert checker.check("+4915123456789").carrier


# ---------------------------------------------------------------- US / Canada block table

@pytest.mark.parametrize("raw,kind,conf,reason,carrier", [
    ("907-202-1234", "mobile", 0.85, "original_assignment_wireless_carrier", "CELLCO PARTNERSHIP DBA VERIZON WIRELESS"),
    ("907-202-5234", "landline", 0.6, "original_assignment_competitive_wireline", "PAETEC BUSINESS LINES LLC"),
    ("907-202-7234", "voip", 0.7, "original_assignment_voip_carrier", "TELNYX LLC"),
    ("907-202-8234", "mobile", 0.75, "original_assignment_wireless_carrier_by_name", "METROPCS, INC."),
    ("907-200-1234", "landline", 0.75, "original_assignment_incumbent_wireline", "ACS OF ANCHORAGE, INC."),
    ("212-736-5000", "landline", 0.75, "original_assignment_incumbent_wireline", "ACS OF ANCHORAGE, INC."),
    ("416-200-1234", "mobile", 0.85, "original_assignment_wireless_carrier", "CELLCO PARTNERSHIP DBA VERIZON WIRELESS"),
    ("907-203-1234", "unknown", 0.0, "company_type_unknown", "MYSTERY TELECOM"),
    ("907-205-1234", "unknown", 0.0, "paging_company_block", "SPOK, INC."),
])
def test_nanp_block_branches(checker, raw, kind, conf, reason, carrier):
    r = checker.check(raw)
    assert (r.type, r.confidence, r.reason, r.carrier, r.source) == (kind, conf, reason, carrier, "nanp_block")
    assert r.valid


def test_nanp_country_comes_from_the_number(checker):
    assert checker.check("416-200-1234").country == "CA"
    assert checker.check("907-200-1234").country == "US"


def test_unassigned_prefix_and_block_are_invalid_when_data_is_fresh(checker):
    for raw, reason in (("907-555-0123", "prefix_not_assigned"), ("907-202-9234", "block_not_assigned")):
        r = checker.check(raw)
        assert (r.valid, r.type, r.reason, r.source) == (False, "invalid", reason, "nanp_block")
        assert r.e164 and r.confidence < 1


def test_unassigned_prefix_is_only_unknown_when_data_is_old(tmp_path):
    old = (dt.date.today() - dt.timedelta(days=200)).isoformat()
    c = Checker("US", table=make_table(tmp_path, built=old))
    r = c.check("907-555-0123")
    assert (r.valid, r.type, r.reason) == (True, "unknown", "prefix_not_assigned_in_old_data")
    assert c.check("907-202-1234").type == "mobile"      # assigned blocks still answer


def test_area_code_missing_from_table_is_unknown(checker):
    r = checker.check("+13105550123")
    assert (r.type, r.reason, r.valid) == ("unknown", "area_code_not_in_block_data", True)


def test_nanp_confidence_is_never_certain(checker):
    for raw in ("907-202-1234", "907-200-1234", "907-202-5234", "907-202-7234"):
        assert 0 < checker.check(raw).confidence < 0.9


# ---------------------------------------------------------------- exact mode (user's own key)

def test_exact_lookup_overrides_block_answer(table):
    calls = []

    def lookup(e164):
        calls.append(e164)
        return {"type": "mobile", "carrier": "T-Mobile USA", "provider": "twilio"}

    c = Checker("US", table=table, lookup=lookup)
    r = c.check("907-200-1234")                      # block says landline; the live lookup says it was ported
    assert (r.type, r.source, r.carrier, r.reason) == ("mobile", "user_lookup", "T-Mobile USA", "live_lookup_twilio")
    assert calls == ["+19072001234"]


def test_exact_lookup_is_not_used_where_ranges_already_answer(table):
    calls = []
    c = Checker("US", table=table, lookup=lambda n: calls.append(n) or {"type": "landline"})
    assert c.check("+447911123456").source == "libphonenumber"
    assert c.check("banana").type == "invalid"
    assert c.check("+18005550199").type == "toll_free"
    assert calls == []


def test_exact_lookup_failure_keeps_the_free_answer(table):
    def boom(e164):
        raise OSError("network down")

    r = Checker("US", table=table, lookup=boom).check("907-200-1234")
    assert (r.type, r.source) == ("landline", "nanp_block")
    assert "exact_lookup_failed" in r.reason


def test_exact_lookup_with_no_answer_keeps_the_free_answer(table):
    r = Checker("US", table=table, lookup=lambda n: {"type": "unknown"}).check("907-200-1234")
    assert (r.type, r.source) == ("landline", "nanp_block")
    assert "exact_lookup_had_no_answer" in r.reason


def test_no_lookup_by_default(table):
    assert Checker("US", table=table).lookup is None


# ---------------------------------------------------------------- helpers

def test_check_many_dedupes_and_keeps_order(checker):
    calls = []
    real = checker.check
    checker.check = lambda n: calls.append(n) or real(n)
    out = check_many(["907-202-1234", "banana", "907-202-1234", None], checker=checker)
    assert [r.type for r in out] == ["mobile", "invalid", "mobile", "invalid"]
    assert len(calls) == 3


def test_module_level_check_uses_the_bundled_table():
    r = check("+442079460958")
    assert r.to_dict()["type"] == "landline"
    assert set(r.to_dict()) == {"input", "valid", "e164", "country", "type", "carrier", "source",
                                "confidence", "reason", "extension"}


# ---------------------------------------------------------------- edge cases promised in docs/edge-cases.md

def test_vanity_number(checker):
    r = checker.check("1-800-FLOWERS")
    assert (r.e164, r.type) == ("+18003569377", "toll_free")


@pytest.mark.parametrize("raw", ["911", "311", "12345", "67890"])
def test_short_codes_are_invalid(checker, raw):
    assert checker.check(raw).type == "invalid"


def test_two_numbers_in_one_cell_are_not_split(checker):
    assert checker.check("907-202-1234 / 907-200-9999").type == "invalid"


def test_paging_company_filed_as_competitive_is_still_unknown(tmp_path):
    from openline.nanp import BlockTable
    import gzip
    path = tmp_path / "t.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(("#format\t1\n#built\t2099-01-01\nR\t907\tAK\nO\t1\tC\tSPOK, INC.\nO\t2\tW\tPAGE PLUS CELLULAR\n"
                  "P\t907\t300\t1\nP\t907\t301\t2\n").encode())
    c = Checker("US", table=BlockTable(str(path)))
    assert c.check("907-300-1234").reason == "paging_company_block"
    assert c.check("907-301-1234").type == "mobile"          # "Page Plus" is a mobile brand, not a pager


@pytest.mark.parametrize("name,kind", [
    ("COMCAST IP PHONE, LLC", "landline"),
    ("CHARTER IP ENABLED SERVICES, LLC", "landline"),
    ("LEVEL 3 COMMUNICATIONS, LLC - TX", "landline"),
    ("BANDWIDTH.COM CLEC, LLC - NY", "voip"),
    ("ONVOY, LLC - CA", "voip"),
    ("PEERLESS NETWORK OF OHIO, LLC", "voip"),
    ("METROPCS NETWORKS, LLC", "mobile"),
    ("FREEDOM MOBILE INC.", "mobile"),
    ("AMERICAN MESSAGING SERVICES, LLC", "unknown"),
])
def test_competitive_carrier_names(tmp_path, name, kind):
    import gzip
    from openline.nanp import BlockTable
    path = tmp_path / "t.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(f"#format\t1\n#built\t2099-01-01\nR\t907\tAK\nO\t1\tC\t{name}\nP\t907\t300\t1\n".encode())
    assert Checker("US", table=BlockTable(str(path))).check("907-300-1234").type == kind
