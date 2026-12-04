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
    ("0011 44 7911 123456", "AU", UK_MOBILE),
    ("001 907 202 1234", "DE", "+19072021234"),
    ("0044 7911 123456", None, UK_MOBILE),
    ("447911123456", "none", UK_MOBILE),
    ("07911 123456", "UK", UK_MOBILE),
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


def test_missing_plus_is_only_assumed_when_there_is_no_default_country(checker):
    r = Checker("none", table=checker.table).check("447911123456")
    assert r.type == "mobile" and r.reason.endswith("assumed_missing_plus")
    assert r.confidence == 0.7 < checker.check("+447911123456").confidence
    # with a default country the same digits are not guessed at: they could be a typo
    r = checker.check("447911123456")
    assert (r.valid, r.type, r.reason) == (False, "invalid", "too_long; valid_with_a_plus_as_GG")


@pytest.mark.parametrize("typo", ["202-456-11112", "(617) 555-12349", "312-555-12345", "9072021234 5", "19072021234 99",
                                  "907 202 12345", "(907) 202-1234-5"])
def test_a_us_number_with_an_extra_digit_never_becomes_a_foreign_number(checker, typo):
    r = checker.check(typo)
    assert (r.valid, r.type, r.e164) == (False, "invalid", None), r


def test_random_us_typos_never_become_foreign_numbers(checker):
    import random
    rng = random.Random(7)
    for _ in range(3000):
        raw = f"({rng.randrange(200, 999)}) {rng.randrange(200, 999)}-{rng.randrange(100000):05d}"
        r = checker.check(raw)
        assert r.type == "invalid" and not r.valid, (raw, r)


@pytest.mark.parametrize("bad", ["USA", "zz", "England", "1", "U"])
def test_unknown_region_is_refused(bad):
    with pytest.raises(ValueError, match="two-letter"):
        Checker(bad)
    with pytest.raises(ValueError):
        Checker("US").check("07911 123456", region=bad)


@pytest.mark.parametrize("region,expect", [("uk", "GB"), ("gb", "GB"), (" us ", "US"), ("none", None), ("", None), (None, None)])
def test_region_spellings(region, expect):
    assert Checker(region).default_region == expect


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


def test_unassigned_prefix_is_invalid_when_data_is_fresh_and_official(checker):
    r = checker.check("907-555-0123")
    assert (r.valid, r.type, r.reason, r.source, r.confidence) == (False, "invalid", "prefix_not_assigned", "nanp_block", 0.85)
    assert r.e164 == "+19075550123"


def test_empty_block_is_unknown_not_invalid(checker):
    # An empty thousands block rests on one unofficial source: too thin to call a number dead.
    r = checker.check("907-202-9234")
    assert (r.valid, r.type, r.reason, r.confidence) == (True, "unknown", "block_not_assigned_unverified", 0.0)


def test_unassigned_prefix_outside_official_coverage_is_unknown(checker):
    # Guam is in the table but (in this fixture) not in the official reports' coverage.
    r = checker.check("+1 671 555 0123")
    assert (r.valid, r.type, r.reason) == (True, "unknown", "prefix_not_assigned_unverified")


def test_unassigned_prefix_is_only_unknown_when_data_is_old(tmp_path):
    old = (dt.date.today() - dt.timedelta(days=200)).isoformat()
    c = Checker("US", table=make_table(tmp_path, built=old))
    r = c.check("907-555-0123")
    assert (r.valid, r.type, r.reason) == (True, "unknown", "prefix_not_assigned_in_old_data")
    assert c.check("907-202-1234").type == "mobile"      # assigned blocks still answer


def test_area_code_missing_from_table_is_unknown(checker):
    r = checker.check("+13105550123")
    assert (r.type, r.reason, r.valid) == ("unknown", "area_code_not_in_block_data", True)


def test_block_table_answers_never_exceed_085(checker):
    for raw in ("907-202-1234", "907-200-1234", "907-202-5234", "907-202-7234", "907-202-8234", "907-555-0123",
                "907-203-1234", "907-205-1234", "907-202-9234", "+13105550123"):
        r = checker.check(raw)
        assert r.source == "nanp_block" and r.confidence <= 0.85, r


@pytest.mark.parametrize("raw,kind", [
    ("+1 876 555 1234", "mobile"),       # Jamaica
    ("+1 242 357 1234", "mobile"),       # Bahamas
    ("+1 684 633 1234", "landline"),     # American Samoa
])
def test_plus_one_countries_answered_by_ranges_get_nanp_caution(checker, raw, kind):
    r = checker.check(raw)
    assert (r.type, r.source, r.confidence) == (kind, "libphonenumber", 0.8)
    assert r.reason.endswith("_range_nanp")


def test_no_plus_one_type_answer_is_above_085():
    """Every +1 region libphonenumber knows: mobile / landline / voip answers stay at or under 0.85."""
    c = Checker("US")
    for region in phonenumbers.SUPPORTED_REGIONS:
        if phonenumbers.country_code_for_region(region) != 1:
            continue
        for t in (T.MOBILE, T.FIXED_LINE, T.VOIP):
            num = phonenumbers.example_number_for_type(region, t)
            if num is None:
                continue
            r = c.check(phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164))
            if r.type in ("mobile", "landline", "voip"):
                assert r.confidence <= 0.85, (region, r)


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


def test_exact_lookup_is_made_once_per_number_however_it_is_written(table):
    calls = []
    c = Checker("US", table=table, lookup=lambda n: calls.append(n) or {"type": "mobile", "provider": "twilio"})
    for raw in ("907-200-1234", "(907) 200-1234", "+1 907 200 1234", "9072001234"):
        assert c.check(raw).source == "user_lookup"
    assert calls == ["+19072001234"]


def test_exact_lookup_stops_after_repeated_failures(table):
    calls = []

    def boom(e164):
        calls.append(e164)
        raise OSError("network down")

    c = Checker("US", table=table, lookup=boom)
    results = [c.check(f"907-200-12{i:02d}") for i in range(10)]
    assert len(calls) == 3
    assert all(r.type == "landline" and r.source == "nanp_block" for r in results)
    assert "exact_lookup_skipped_after_failures" in results[-1].reason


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

def test_vanity_number_is_converted_and_flagged(checker):
    r = checker.check("1-800-FLOWERS")
    assert (r.e164, r.type) == ("+18003569377", "toll_free")
    assert r.reason == "toll_free_range; letters_read_as_digits"
    assert "letters_read_as_digits" not in checker.check("1-800-356-9377").reason


@pytest.mark.parametrize("raw", ["+1 907 202 1234 (fax)", "cell: 907-202-1234", "Phone: (907) 202-1234", "907-202-1234 mobile",
                                 "Tel. 907-202-1234", "907-202-1234 (home)", "work 907.202.1234"])
def test_labels_next_to_a_number_are_not_read_as_digits(checker, raw):
    r = checker.check(raw)
    assert (r.e164, r.type) == ("+19072021234", "mobile")
    assert "letters_read_as_digits" not in r.reason


def test_label_does_not_swallow_an_extension(checker):
    r = checker.check("office 907-202-1234 ext 22")
    assert (r.e164, r.extension) == ("+19072021234", "22")


@pytest.mark.parametrize("raw", ["fax", "home", "phone:", "(mobile)"])
def test_label_alone_is_not_a_number(checker, raw):
    assert checker.check(raw).reason == "not_a_number"


@pytest.mark.parametrize("raw", ["911", "311", "12345", "67890"])
def test_short_codes_are_invalid(checker, raw):
    assert checker.check(raw).type == "invalid"


@pytest.mark.parametrize("raw", ["907-202-1234 / 907-200-9999", "907 202 1234, 907 200 9999", "907-202-1234; 9072009999",
                                 "+1 907 202 1234 or +1 907 200 9999", "907-202-1234 | 907-200-9999"])
def test_several_numbers_in_one_cell_uses_the_first_and_says_so(checker, raw):
    r = checker.check(raw)
    assert (r.e164, r.type) == ("+19072021234", "mobile")
    assert r.reason.endswith("first_of_several_numbers_in_cell")


@pytest.mark.parametrize("raw", ["907-202-1234 Joe", "Call 907-202-1234", "Joe Smith 907.202.1234 (cell)", "907-202-1234 - mom",
                                 "ask for Dana: 907 202 1234"])
def test_names_and_words_around_a_number_are_ignored(checker, raw):
    r = checker.check(raw)
    assert (r.e164, r.type) == ("+19072021234", "mobile")
    assert "letters_read_as_digits" not in r.reason


@pytest.mark.parametrize("raw,ext", [("office 907-202-1234 x22", "22"), ("Joe 907-202-1234 ext 5", "5"),
                                     ("+1 907 202 1234;ext=9", "9"), ("907-202-1234 extension 7", "7")])
def test_extension_markers_are_not_flagged_as_letters(checker, raw, ext):
    r = checker.check(raw)
    assert (r.e164, r.extension) == ("+19072021234", ext)
    assert "letters_read_as_digits" not in r.reason


def test_spaced_vanity_number_keeps_its_letters(checker):
    r = checker.check("1 800 FLOWERS")
    assert r.e164 == "+18003569377" and "letters_read_as_digits" in r.reason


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


# ---------------------------------------------------------------- review round 3: input cleaning must not invent numbers

@pytest.mark.parametrize("raw", ["61980 Mon 55388", "3615 code Rd Apt 3 22185", "APT Inc 42366 MON 36081", "907 Mon 2021234",
                                 "(907) 202-1234 then press 3", "https://example.com/9072021234", "907 HOME NOW",
                                 "907 MON 2021", "v9.0.7202.1234", "ext 9072021234", "x9072021234"])
def test_text_mixed_into_digits_never_becomes_a_number(checker, raw):
    r = checker.check(raw)
    assert (r.valid, r.type, r.e164) == (False, "invalid", None), r


def test_fuzz_words_between_digit_groups_never_become_a_number(checker):
    import random
    rng = random.Random(11)
    words = ["Mon", "Rd", "Apt", "code", "Inc", "St", "Suite", "Box", "Unit", "Tue", "North", "AB", "x", "No"]
    made = 0
    for _ in range(4000):
        left = "".join(rng.choice("0123456789") for _ in range(rng.randrange(1, 7)))
        right = "".join(rng.choice("0123456789") for _ in range(rng.randrange(1, 7)))
        raw = f"{left} {rng.choice(words)} {right}"
        r = checker.check(raw)
        made += r.valid
        assert not r.valid or r.extension, (raw, r)        # "907 x 55" style extensions aside, nothing is valid
    assert made == 0


def test_fuzz_street_addresses_never_become_a_number(checker):
    import random
    rng = random.Random(5)
    streets = ["Main St", "Oak Ave", "5th Ave", "Route 9", "Elm Rd Apt 3", "Hwy 101 Suite 200"]
    for _ in range(3000):
        raw = f"{rng.randrange(1, 99999)} {rng.choice(streets)} {rng.randrange(10000, 99999)}"
        assert not checker.check(raw).valid, raw


@pytest.mark.parametrize("raw,e164", [
    ("1-800-TEXT-NOW", "+18008398669"), ("1-888-WORK-NOW", "+18889675669"), ("1 800 SMS 1234", "+18007671234"),
    ("1 800 555 HELP", "+18005554357"), ("1-800-555-HELP", "+18005554357"), ("1 800 FLOWERS", "+18003569377"),
])
def test_vanity_numbers_with_label_words_or_spaces(checker, raw, e164):
    r = checker.check(raw)
    assert (r.e164, r.type) == (e164, "toll_free") and r.reason.endswith("letters_read_as_digits")


def test_letters_are_only_read_as_digits_for_toll_free_and_premium(checker):
    assert checker.check("907-202-CALL").reason == "letters_in_number"
    assert checker.check("1-900-555-HELP").type in ("premium", "invalid")


@pytest.mark.parametrize("raw", ["907-202-1234 Joe's", "907-202-1234 O'Brien", "Order #9072021234", "Joe Smith 907.202.1234"])
def test_words_dropped_from_the_edges_are_flagged(checker, raw):
    r = checker.check(raw)
    assert r.e164 == "+19072021234" and "words_removed" in r.reason


@pytest.mark.parametrize("raw", ["cell: 907-202-1234", "cell:907-202-1234", "+1 907 202 1234 (fax)", "Tel. 907-202-1234",
                                 "907-202-1234 mobile", "tel:+1-907-202-1234;phone-context=example.com"])
def test_plain_labels_are_dropped_without_a_flag(checker, raw):
    r = checker.check(raw)
    assert (r.e164, r.reason) == ("+19072021234", "original_assignment_wireless_carrier")


@pytest.mark.parametrize("raw", ["907-202-1234\n907-200-9999", "907-202-1234\t907-200-9999", "907-202-1234 & 907-200-9999"])
def test_several_numbers_split_on_newline_tab_and_ampersand(checker, raw):
    r = checker.check(raw)
    assert r.e164 == "+19072021234" and r.reason.endswith("first_of_several_numbers_in_cell")


@pytest.mark.parametrize("region,raw", [("GB", "0114 9807160"), ("GB", "0113 49612345"), ("JP", "011-49909514"),
                                        ("IT", "011 4420794609"), ("GB", "011 44 7911 123456"), ("BR", "011 4420794609")])
def test_011_is_not_a_dialling_prefix_where_it_is_an_area_code(table, region, raw):
    r = Checker(region, table=table).check(raw)
    assert r.country in (None, region), r                  # never reinterpreted as another country


@pytest.mark.parametrize("region,area", [("GB", "0114"), ("GB", "0113"), ("GB", "0116"), ("JP", "011"), ("IT", "011")])
def test_fuzz_011_typos_never_become_another_country(table, region, area):
    import random
    rng = random.Random(3)
    c = Checker(region, table=table)
    for _ in range(3000):
        raw = area + " " + "".join(rng.choice("0123456789") for _ in range(rng.randrange(5, 10)))
        r = c.check(raw)
        assert r.country in (None, region), (raw, r)


def test_real_local_numbers_with_011_still_work(table):
    assert Checker("GB", table=table).check("0114 496 0123").e164 == "+441144960123"       # Sheffield (Ofcom drama range)
    assert Checker("US", table=table).check("011 44 7911 123456").e164 == "+447911123456"   # from the US, 011 is the prefix


def test_fuzz_us_typos_of_every_kind_stay_in_plus_one(checker):
    import random
    rng = random.Random(9)
    for _ in range(4000):
        d = list(f"907202{rng.randrange(10000):04d}")
        op = rng.choice("idsx")
        k = rng.randrange(len(d))
        if op == "i":
            d.insert(k, rng.choice("0123456789"))
        elif op == "d":
            d.insert(k, d[k])
        elif op == "s" and k + 1 < len(d):
            d[k], d[k + 1] = d[k + 1], d[k]
        else:
            del d[k]
        r = checker.check("".join(d))
        assert r.e164 is None or r.e164.startswith("+1"), ("".join(d), r)


# ---------------------------------------------------------------- review round 4

@pytest.mark.parametrize("region,raw", [("NG", "00203 123 4567"), ("AU", "00498 962 246"), ("TW", "00912 345 678"),
                                        ("TH", "0081 234 5678"), ("BR", "004316517")])
def test_doubled_zero_is_not_another_countrys_prefix(table, region, raw):
    r = Checker(region, table=table).check(raw)
    assert r.country in (None, region), r


def test_openline_never_reads_a_local_typo_as_another_country_in_any_region(table):
    """Every region: mistype its example numbers (insert / double / delete a digit) and check that
    openline never lands in a different country than libphonenumber's own plain reading would."""
    import random
    rng = random.Random(21)
    for region in sorted(phonenumbers.SUPPORTED_REGIONS):
        c = Checker(region, table=table)
        for t in (T.MOBILE, T.FIXED_LINE):
            ex = phonenumbers.example_number_for_type(region, t)
            if ex is None:
                continue
            national = phonenumbers.format_number(ex, phonenumbers.PhoneNumberFormat.NATIONAL)
            for _ in range(25):
                d = list(national)
                k = rng.randrange(len(d))
                op = rng.choice("idz")
                if op == "i":
                    d.insert(k, rng.choice("0123456789"))
                elif op == "d":
                    d.insert(k, d[k])
                else:
                    d.insert(0, "0")
                raw = "".join(d)
                r = c.check(raw)
                if r.country in (None, region):
                    continue
                try:      # a different country is only acceptable if libphonenumber alone reads it that way
                    plain = phonenumbers.parse(raw, region)
                    ok = phonenumbers.is_valid_number(plain) and phonenumbers.region_code_for_number(plain) == r.country
                except phonenumbers.NumberParseException:
                    ok = False
                assert ok, (region, raw, r)


def test_exact_mode_keeps_the_notes_about_how_the_cell_was_read(table):
    look = lambda e: {"type": "mobile", "provider": "twilio"}
    c = Checker("US", table=table, lookup=look)
    assert c.check("Acct 9072001234").reason == "live_lookup_twilio; words_removed"
    assert c.check("907-200-1234 / 907-202-1234").reason == "live_lookup_twilio; first_of_several_numbers_in_cell"
    r = Checker("none", table=table, lookup=look).check("19072001234")
    assert (r.reason, r.confidence) == ("live_lookup_twilio; assumed_missing_plus", 0.7)
    assert c.check("907-200-1234").confidence == 0.98


@pytest.mark.parametrize("raw", ["$907-202-1234", "877618408,38 €", "£402432130", "9072021234.00", "800734071.00", "¥9072021234"])
def test_prices_are_not_phone_numbers(checker, raw):
    assert checker.check(raw).type == "invalid"


def test_plus_hint_only_for_bare_digits(checker):
    assert checker.check("447911123456").reason == "too_long; valid_with_a_plus_as_GG"
    assert checker.check("202-456-11112").reason == "too_long"
    assert checker.check("(907) 202-12345").reason == "too_long"


# ---------------------------------------------------------------- review round 5

@pytest.mark.parametrize("region,raw,first", [
    ("DE", "Tel. 0221/9876543, Fax 0221/1234567", "+492219876543"),
    ("DE", "089/2345678, 089/2345679", "+49892345678"),
    ("AT", "01/5123456, 0664/1234567", "+4315123456"),
    ("DE", "030/123456", "+4930123456"),
])
def test_area_slash_number_is_one_number(table, region, raw, first):
    r = Checker(region, table=table).check(raw)
    assert r.e164 == first, r


def test_a_cell_with_several_numbers_gives_the_first_or_nothing(table):
    """Property: two valid numbers joined by any separator -> the first one, or invalid. Never a third number."""
    import random
    rng = random.Random(17)
    seps = [", ", " / ", "/", "; ", " | ", "\n", " or ", " - ", "  ", ",", " & "]
    for region in ("US", "DE", "AT", "GB", "FR", "IT", "JP", "AU", "BR", "ES", "IN", "ZA", "MX", "NL"):
        c = Checker(region, table=table)
        pool = []
        for t in (T.MOBILE, T.FIXED_LINE):
            ex = phonenumbers.example_number_for_type(region, t)
            if ex is None:
                continue
            nsn = str(ex.national_number)
            for _ in range(40):
                cand = phonenumbers.parse("+" + str(ex.country_code) + nsn[:-4] + f"{rng.randrange(10000):04d}", None)
                if phonenumbers.is_valid_number(cand) and not (region == "US"):
                    pool.append(cand)
        if region == "US":
            pool = [phonenumbers.parse(f"+1907202{rng.randrange(8000):04d}", None) for _ in range(40)]
        for _ in range(150):
            a, b = rng.choice(pool), rng.choice(pool)
            fmt = rng.choice([phonenumbers.PhoneNumberFormat.NATIONAL, phonenumbers.PhoneNumberFormat.INTERNATIONAL])
            sa, sb = phonenumbers.format_number(a, fmt), phonenumbers.format_number(b, fmt)
            if region in ("DE", "AT") and rng.random() < 0.5:        # 0221 9876543 -> 0221/9876543
                sa, sb = sa.replace(" ", "/", 1), sb.replace(" ", "/", 1)
            raw = sa + rng.choice(seps) + sb
            r = c.check(raw)
            want = phonenumbers.format_number(a, phonenumbers.PhoneNumberFormat.E164)
            assert r.e164 in (None, want), (region, raw, r)


@pytest.mark.parametrize("raw", ["20245611.00", "80073407.00", "2024561111,00", "5207029122,44", "9072021.5", "3012345.00"])
def test_decimal_amounts_are_prices(checker, raw):
    r = checker.check(raw)
    assert (r.type, r.reason) == ("invalid", "looks_like_a_price")


@pytest.mark.parametrize("region,raw", [("ES", "011 44 20 7946 0018"), ("RU", "00 495 123 4567"), ("SG", "0018007873299"),
                                        ("PL", "0049 30 123456"), ("MX", "011 44 20 7946 0018")])
def test_another_countrys_prefix_is_never_read_outside_north_america(table, region, raw):
    r = Checker(region, table=table).check(raw)
    try:
        plain = phonenumbers.parse(raw, region)
        native = phonenumbers.region_code_for_number(plain) if phonenumbers.is_valid_number(plain) else None
    except phonenumbers.NumberParseException:
        native = None
    assert r.country in (None, region, native), r


def test_00_in_a_north_american_list_is_flagged_and_capped(checker):
    r = checker.check("0044 7911 123456")
    assert (r.e164, r.reason, r.confidence) == ("+447911123456", "mobile_range; read_00_as_dialling_prefix", 0.7)
    r = checker.check("011 44 7911 123456")            # 011 is North America's own prefix: nothing assumed
    assert (r.reason, r.confidence) == ("mobile_range", 0.95)
    r = Checker("none", table=checker.table).check("0044 7911 123456")
    assert r.reason == "mobile_range"


def test_no_foreign_reading_of_00_goes_unflagged_in_plus_one(checker):
    import random
    rng = random.Random(4)
    for _ in range(3000):
        raw = "00" + f"{rng.randrange(200, 999)}{rng.randrange(200, 999)}{rng.randrange(10000):04d}"
        r = checker.check(raw)
        if r.valid:
            assert "read_00_as_dialling_prefix" in r.reason and r.confidence <= 0.7, (raw, r)


@pytest.mark.parametrize("region,raw", [("JP", "田中090-1234-5678"), ("RU", "Иван+79161234567"), ("US", "Joe9072021234"),
                                        ("US", "example.com/9072021234/2320070")])
def test_letters_of_any_alphabet_glued_to_a_number_are_not_dropped_silently(table, region, raw):
    r = Checker(region, table=table).check(raw)
    assert r.type == "invalid" or "words_removed" in r.reason, r


def test_name_in_another_alphabet_with_a_space_is_flagged(table):
    r = Checker("JP", table=table).check("田中 090-1234-5678")
    assert r.e164 == "+819012345678" and "words_removed" in r.reason


# ---------------------------------------------------------------- review round 6

@pytest.mark.parametrize("raw", ["1E+30", "1e28", "9E+99", "398e99132106", "+49e30123455", "1E+19", "-1E+400"])
def test_huge_scientific_notation_never_crashes(checker, raw):
    r = checker.check(raw)
    assert r.type == "invalid"


def test_one_bad_cell_cannot_crash_a_run(checker, monkeypatch):
    import openline.checker as mod
    monkeypatch.setattr(mod, "clean_cell", lambda raw: (_ for _ in ()).throw(RuntimeError("boom")))
    r = checker.check("907-202-1234")
    assert (r.type, r.reason) == ("invalid", "could_not_read (RuntimeError)")


@pytest.mark.parametrize("region,raw", [
    ("DE", "030 123456 ext 1-2"), ("AT", "01 234567 ext 12 3"), ("DE", "030 123456 x 12 3"), ("AT", "066 ext.4-123191"),
    ("GB", "0121-2x34-5619"), ("US", "907-2x02-1234"), ("US", "907 202 ext 1234"), ("NL", "020 123 4567 ext 1.2"),
    ("IN", "98765 x 43210"), ("NG", "0803 ext 123 4567"),
])
def test_an_extension_marker_never_puts_digits_into_the_number(table, region, raw):
    r = Checker(region, table=table).check(raw)
    if r.valid:                                   # if it is read at all, it is read exactly as written
        main = phonenumbers.normalize_digits_only(raw.lower().split("ext")[0].split("x")[0])
        assert r.e164.endswith(main.lstrip("0")) and r.extension, r
    else:
        assert r.type == "invalid"


def test_the_number_reported_is_always_written_in_the_cell(table):
    """Property over every region: number + extension marker + extension digits with odd separators,
    and an x dropped into the middle of a number. Whatever comes back valid has its national digits
    (and its extension digits) in the cell, in order."""
    import random
    rng = random.Random(33)
    markers = [" ext ", " x ", " x", "x", " ext.", " EXT ", " #", ";ext=", " extension "]
    for region in sorted(phonenumbers.SUPPORTED_REGIONS):
        ex = phonenumbers.example_number_for_type(region, T.FIXED_LINE) or phonenumbers.example_number_for_type(region, T.MOBILE)
        if ex is None:
            continue
        national = phonenumbers.format_number(ex, phonenumbers.PhoneNumberFormat.NATIONAL)
        c = Checker(region, table=table)
        for _ in range(12):
            extd = "".join(rng.choice("0123456789") for _ in range(rng.randrange(1, 5)))
            k = rng.randrange(1, len(extd) + 1)
            ext_text = extd[:k] + rng.choice(["", " ", "-", "."]) + extd[k:]
            if rng.random() < 0.3:
                pos = rng.randrange(1, len(national))
                raw = national[:pos] + rng.choice(["x", " x ", "ext"]) + national[pos:]
            else:
                raw = national + rng.choice(markers) + ext_text
            r = c.check(raw)
            if not r.valid:
                continue
            written = phonenumbers.normalize_digits_only(raw)
            nsn = r.e164[1 + len(str(phonenumbers.parse(r.e164).country_code)):]
            nat = phonenumbers.normalize_digits_only(
                phonenumbers.format_number(phonenumbers.parse(r.e164), phonenumbers.PhoneNumberFormat.NATIONAL))
            tail = r.extension or ""
            assert written.endswith(nsn + tail) or written.endswith(nat + tail), (region, raw, r)
            assert ("x" in raw.lower() or "#" in raw or "ext" in raw.lower()) == bool(r.extension), (region, raw, r)


@pytest.mark.parametrize("region,raw", [("CH", "848.644.409,32"), ("DE", "0221.987.654,32"), ("US", "1,234,567.89"),
                                        ("US", "202.456.1111,44"), ("US", "9072021234,5")])
def test_amounts_with_thousands_separators_and_unmarked_extensions(table, region, raw):
    assert Checker(region, table=table).check(raw).type == "invalid"


def test_french_dotted_numbers_are_not_prices(table):
    assert Checker("FR", table=table).check("01.42.68.53.00").e164 == "+33142685300"
    assert Checker("US", table=table).check("907.202.1234").e164 == "+19072021234"


def test_011_with_no_default_country_is_flagged(table):
    r = Checker("none", table=table).check("011 44 7911 123456")
    assert (r.e164, r.confidence) == ("+447911123456", 0.7) and r.reason.endswith("read_011_as_dialling_prefix")
    assert Checker("none", table=table).check("0044 7911 123456").reason == "mobile_range"


def test_malformed_pooled_rows_are_ignored(tmp_path):
    import gzip
    from openline.nanp import BlockTable
    path = tmp_path / "t.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(("#format\t1\n#built\t2026-01-01\nR\t907\tAK\nO\t1\tW\tA WIRELESS\nB\t907\t300\t1,1,1\nP\t907\t301\t1,1\n"
                  "P\t907\t302\t1\n").encode())
    c = Checker("US", table=BlockTable(str(path)))
    for n in ("907-300-9234", "907-301-1234"):
        assert c.check(n).type in ("unknown", "invalid")
    assert c.check("907-302-1234").type == "mobile"


# ---------------------------------------------------------------- review round 7 (passed; these were its should-fix items)

@pytest.mark.parametrize("region,raw", [("US", "20245611.11 USD"), ("US", "USD 20245611.11"), ("US", "20245611.11 dollars"),
                                        ("GB", "2079460.01 GBP"), ("DE", "EUR 1.234.567,89")])
def test_prices_with_a_currency_word(table, region, raw):
    assert Checker(region, table=table).check(raw).reason == "looks_like_a_price"


@pytest.mark.parametrize("raw", ["11 15-2345-6789", "+54 11 15 2345 6789", "011 15-2345-6789", "+54 9 11 2345-6789"])
def test_argentine_mobile_forms(table, raw):
    assert Checker("AR", table=table).check(raw).e164 == "+5491123456789"


def test_check_never_raises_for_any_cell(checker):
    class Odd:
        def __str__(self):
            raise ValueError("no")
    for raw in (10 ** 5000, Odd(), object(), b"9072021234", 3.5, [], {"a": 1}):
        assert checker.check(raw).type in ("invalid", "mobile")
    with pytest.raises(ValueError):
        checker.check("907-202-1234", region="zz")       # a bad region still raises: that is the caller's mistake


def test_negative_scientific_notation_is_not_a_number(checker):
    assert checker.check("-1.9072021234E+10").type == "invalid"
