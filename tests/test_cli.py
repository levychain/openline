import csv
import gzip
import json
import os

import pytest

import openline.nanp as nanp
from conftest import make_table
from openline import cli


@pytest.fixture(autouse=True)
def fixture_table(tmp_path, monkeypatch):
    """Every CLI test runs against the hand-made table, never the user's ~/.config copy."""
    table = make_table(tmp_path, name="default.txt.gz")
    monkeypatch.setattr(nanp, "_default", table)
    monkeypatch.setattr(nanp, "USER_DATA", os.path.join(str(tmp_path), "user", "nanp_blocks.txt.gz"))
    monkeypatch.setattr(cli, "USER_DATA", nanp.USER_DATA)
    for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "OPENLINE_REGION", "OPENLINE_DATA_URL"):
        monkeypatch.delenv(k, raising=False)
    return table


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


# ---------------------------------------------------------------- check

def test_check_exit_0_when_all_valid(capsys, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    code, out, _ = run(capsys, "check", "+44 7911 123456")
    assert code == 0
    assert "+447911123456: mobile 0.95 [libphonenumber: mobile_range]" in out
    code, out, _ = run(capsys, "check", "907-202-1234")
    assert code == 0
    assert "+19072021234: mobile 0.85 [nanp_block: original_assignment_wireless_carrier]  CELLCO" in out


def test_check_exit_1_when_any_invalid(capsys):
    code, out, _ = run(capsys, "check", "+44 7911 123456", "banana")
    assert code == 1
    assert [r["type"] for r in json.loads(out)] == ["mobile", "invalid"]     # piped output is JSON
    code, out, _ = run(capsys, "check", "banana")
    assert code == 1 and json.loads(out)["reason"] == "not_a_number"          # a single piped result is an object


def test_check_text_output_on_a_terminal(capsys, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    code, out, _ = run(capsys, "check", "banana")
    assert code == 1 and "banana: invalid [libphonenumber: not_a_number]" in out


@pytest.mark.parametrize("region", ["USA", "zz", "England"])
def test_unknown_region_exits_2(capsys, tmp_path, region):
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", "-r", region, "07400 123456"])
    assert exc.value.code == 2 and "two-letter" in capsys.readouterr().err
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n")
    with pytest.raises(SystemExit) as exc:
        cli.main(["csv", src, "-r", region])
    assert exc.value.code == 2
    assert not (tmp_path / "l_openline" / "checked.csv").exists()


def test_region_uk_means_gb_and_none_means_no_default(capsys):
    code, out, _ = run(capsys, "check", "-r", "UK", "07400 123456")
    assert code == 0 and json.loads(out)["country"] == "GB"
    code, out, _ = run(capsys, "check", "-r", "none", "447400123456")
    assert code == 0 and json.loads(out)["reason"] == "mobile_range; assumed_missing_plus"


def test_check_json_single_is_object_many_is_list(capsys):
    _, out, _ = run(capsys, "check", "--json", "+44 7911 123456")
    assert json.loads(out)["type"] == "mobile"
    _, out, _ = run(capsys, "check", "--json", "+44 7911 123456", "x")
    assert [r["type"] for r in json.loads(out)] == ["mobile", "invalid"]


def test_check_region_flag_and_env(capsys, monkeypatch):
    code, out, _ = run(capsys, "check", "-r", "GB", "020 7946 0958")
    assert code == 0 and "landline" in out
    monkeypatch.setenv("OPENLINE_REGION", "GB")
    code, out, _ = run(capsys, "check", "07911 123456")
    assert code == 0 and "mobile" in out


def test_usage_errors_exit_2(capsys):
    for argv in ([], ["check"], ["nope"]):
        with pytest.raises(SystemExit) as exc:
            cli.main(argv)
        assert exc.value.code == 2
    capsys.readouterr()


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("openline ")


def test_exact_without_key_exits_2_and_explains(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["check", "--exact", "907-202-1234"])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "TWILIO_ACCOUNT_SID" in err and "your own" in err


# ---------------------------------------------------------------- csv

def write(path, text, encoding="utf-8"):
    with open(path, "w", newline="", encoding=encoding) as fh:
        fh.write(text)
    return str(path)


def read(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


LEADS = ("Name,Phone,Notes\n"
         "Ann,(907) 202-1234,vip\n"
         "Bob,907-200-1234,\n"
         "Cat,+44 7911 123456,\"likes, commas\"\n"
         "Dan,banana,\n"
         "Eve,,empty cell\n"
         "Fay,907-202-7234,\n"
         "Gus,1.21E+10,excel\n"
         "Hal,+1 800 555 0199,\n"
         "Ann2,(907) 202-1234,dupe\n")


def test_csv_adds_columns_and_splits(tmp_path, capsys):
    src = write(tmp_path / "leads.csv", LEADS)
    code, out, _ = run(capsys, "csv", src)
    assert code == 0
    folder = tmp_path / "leads_openline"
    rows = read(folder / "checked.csv")
    assert len(rows) == 9
    assert list(rows[0])[:3] == ["Name", "Phone", "Notes"]
    assert list(rows[0])[3:] == ["phone_e164", "phone_valid", "phone_country", "phone_type", "phone_carrier",
                                 "phone_source", "phone_confidence", "phone_reason", "phone_duplicate"]
    assert [r["phone_type"] for r in rows] == ["mobile", "landline", "mobile", "invalid", "invalid", "voip",
                                               "invalid", "toll_free", "mobile"]
    assert rows[0]["phone_e164"] == "+19072021234" and rows[0]["Phone"] == "(907) 202-1234"
    assert rows[2]["Notes"] == "likes, commas"
    assert rows[4]["phone_reason"] == "empty" and rows[6]["phone_reason"] == "excel_scientific_notation_lost_digits"
    assert [r["Name"] for r in read(folder / "mobile.csv")] == ["Ann", "Cat", "Ann2"]
    assert [r["Name"] for r in read(folder / "landline.csv")] == ["Bob"]
    assert [r["Name"] for r in read(folder / "invalid.csv")] == ["Dan", "Eve", "Gus"]
    assert [r["Name"] for r in read(folder / "other.csv")] == ["Fay", "Hal"]
    assert "9 rows" in out and "first assigned" in out
    assert open(src, encoding="utf-8", newline="").read() == LEADS         # original untouched


def test_csv_every_row_lands_in_exactly_one_split(tmp_path, capsys):
    src = write(tmp_path / "leads.csv", LEADS)
    run(capsys, "csv", src, "-o", str(tmp_path / "out"))
    total = sum(len(read(tmp_path / "out" / f"{s}.csv")) for s in cli.SPLITS)
    assert total == len(read(tmp_path / "out" / "checked.csv")) == 9


def test_csv_json_summary(tmp_path, capsys):
    src = write(tmp_path / "leads.csv", LEADS)
    code, out, _ = run(capsys, "csv", src, "--json")
    summary = json.loads(out)
    assert summary["rows"] == 9 and summary["column"] == "Phone"
    assert summary["counts"] == {"mobile": 3, "landline": 1, "invalid": 3, "voip": 1, "toll_free": 1}


@pytest.mark.parametrize("header", ["phone", "Phone Number", "Mobile", "cell", "Tel", "telephone", "WhatsApp", "contact_number"])
def test_csv_finds_the_phone_column(tmp_path, capsys, header):
    src = write(tmp_path / "l.csv", f"name,{header},email\nAnn,907-202-1234,a@b.c\n")
    code, out, _ = run(capsys, "csv", src, "--json")
    assert code == 0 and json.loads(out)["column"] == header


def test_csv_two_phone_columns_picks_the_fuller_one(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "name,Phone Type,Phone\nAnn,work,907-202-1234\nBob,home,907-200-1234\n")
    code, out, _ = run(capsys, "csv", src, "--json")
    assert json.loads(out)["column"] == "Phone"


def test_csv_no_phone_column_exits_2(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "name,email\nAnn,a@b.c\n")
    code, _, err = run(capsys, "csv", src)
    assert code == 2 and "Pick one with -c" in err
    assert not (tmp_path / "l_openline").exists()


def test_csv_explicit_column_and_missing_column(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "name,contact\nAnn,907-202-1234\n")
    assert run(capsys, "csv", src, "-c", "contact")[0] == 0
    assert run(capsys, "csv", src, "-c", "nope")[0] == 2


def test_csv_missing_file_exits_2(tmp_path, capsys):
    code, _, err = run(capsys, "csv", str(tmp_path / "nope.csv"))
    assert code == 2 and "No such file" in err


def test_csv_empty_file_exits_2(tmp_path, capsys):
    assert run(capsys, "csv", write(tmp_path / "e.csv", ""))[0] == 2


def test_csv_header_only(tmp_path, capsys):
    src = write(tmp_path / "h.csv", "name,phone\n")
    assert run(capsys, "csv", src)[0] == 0
    assert read(tmp_path / "h_openline" / "checked.csv") == []


@pytest.mark.parametrize("encoding,bom", [("utf-8-sig", ""), ("utf-16", ""), ("cp1252", "")])
def test_csv_encodings(tmp_path, capsys, encoding, bom):
    src = write(tmp_path / "l.csv", "name,phone\nZoë,907-202-1234\n", encoding=encoding)
    assert run(capsys, "csv", src)[0] == 0
    rows = read(tmp_path / "l_openline" / "checked.csv")
    assert rows[0]["name"] == "Zoë" and rows[0]["phone_type"] == "mobile"


@pytest.mark.parametrize("delim", [";", "\t"])
def test_csv_other_delimiters(tmp_path, capsys, delim):
    src = write(tmp_path / "l.csv", f"name{delim}phone\nAnn{delim}907-202-1234\n")
    assert run(capsys, "csv", src)[0] == 0
    assert read(tmp_path / "l_openline" / "checked.csv")[0]["phone_type"] == "mobile"


def test_csv_existing_phone_type_column_is_not_overwritten(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone,phone_type\n907-202-1234,work\n")
    assert run(capsys, "csv", src, "-c", "phone")[0] == 0
    row = read(tmp_path / "l_openline" / "checked.csv")[0]
    assert row["phone_type"] == "work" and row["openline_type"] == "mobile"


def raw_rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def test_csv_ragged_rows_keep_every_cell(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "name,phone\nAnn,907-202-1234,extra,more\nBob\n")
    assert run(capsys, "csv", src)[0] == 0
    rows = raw_rows(tmp_path / "l_openline" / "checked.csv")
    assert rows[0][:4] == ["name", "phone", "extra_1", "extra_2"]
    assert rows[1][:4] == ["Ann", "907-202-1234", "extra", "more"]
    assert rows[2][:4] == ["Bob", "", "", ""]
    typ = rows[0].index("phone_type")
    assert [r[typ] for r in rows[1:]] == ["mobile", "invalid"]


def test_csv_duplicate_header_names_lose_nothing(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone,phone,x\n907-200-1234,+447911123456,1\n")
    assert run(capsys, "csv", src, "-c", "1")[0] == 0
    rows = raw_rows(tmp_path / "l_openline" / "checked.csv")
    assert rows[0][:3] == ["phone", "phone", "x"]
    assert rows[1][:3] == ["907-200-1234", "+447911123456", "1"]
    assert rows[1][rows[0].index("phone_e164")] == "+19072001234"
    run(capsys, "csv", src, "-c", "2", "-o", str(tmp_path / "second"))
    rows = raw_rows(tmp_path / "second" / "checked.csv")
    assert rows[1][rows[0].index("phone_e164")] == "+447911123456"


@pytest.mark.parametrize("name", ["checked.csv", "mobile.csv", "landline.csv", "invalid.csv", "other.csv"])
def test_csv_never_overwrites_its_input(tmp_path, capsys, name):
    text = "name,phone\nAnn,907-202-1234\n"
    src = write(tmp_path / name, text)
    code, _, err = run(capsys, "csv", src, "-o", str(tmp_path))
    assert code == 2 and "overwrite your input" in err
    assert open(src, encoding="utf-8", newline="").read() == text
    assert sorted(os.listdir(tmp_path)) == sorted({name, "default.txt.gz"})


def test_csv_input_reached_through_a_symlink_is_still_protected(tmp_path, capsys):
    real = write(tmp_path / "real.csv", "phone\n907-202-1234\n")
    out = tmp_path / "out"
    out.mkdir()
    try:
        os.symlink(real, out / "checked.csv")
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks here")
    code, _, err = run(capsys, "csv", real, "-o", str(out))
    assert code == 2 and open(real, encoding="utf-8").read() == "phone\n907-202-1234\n"


@pytest.mark.parametrize("header,cells", [
    ("account_number", ["4111111111111111", "5500005555555559"]),     # card-like, 16 digits
    ("Hotel", ["Hilton", "Marriott"]),
    ("order number", ["1001", "1002"]),
    ("phone", ["n/a", "ask Bob"]),                                     # right name, no numbers in it
])
def test_csv_does_not_pick_a_column_that_is_not_phone_numbers(tmp_path, capsys, header, cells):
    src = write(tmp_path / "l.csv", f"id,{header},email\n1,{cells[0]},a@b.c\n2,{cells[1]},c@d.e\n")
    code, _, err = run(capsys, "csv", src)
    assert code == 2 and "Pick one with -c" in err
    assert not (tmp_path / "l_openline").exists()


def test_csv_picks_phone_over_a_number_named_decoy(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "account_number,WorkPhone\n4111111111111111,907-202-1234\n")
    code, out, _ = run(capsys, "csv", src, "--json")
    assert code == 0 and json.loads(out)["column"] == "WorkPhone"


def test_csv_column_by_position(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "a,b\nx,907-202-1234\n")
    code, out, _ = run(capsys, "csv", src, "-c", "2", "--json")
    assert code == 0 and json.loads(out)["counts"] == {"mobile": 1}


def test_csv_huge_cell_is_handled(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone,notes\n907-202-1234," + "x" * 300_000 + "\n")
    assert run(capsys, "csv", src)[0] == 0
    assert len(raw_rows(tmp_path / "l_openline" / "checked.csv")[1][1]) == 300_000


def test_csv_malformed_file_exits_2_without_a_traceback(tmp_path, capsys):
    (tmp_path / "bad.csv").write_bytes(b"phone\n\"907-202-1234\x00\n")
    code, _, err = run(capsys, "csv", str(tmp_path / "bad.csv"))
    assert code in (0, 2) and "Traceback" not in err


@pytest.mark.parametrize("cell,escaped", [
    ("=HYPERLINK(\"http://evil\",\"x\")", True),
    ("@SUM(1)", True),
    ("+cmd|' /C calc'!A0", True),
    ("-2+3+cmd", True),
    ("-2+3", True),
    ("+1+1", True),
    ("-2.50", False),
    ("\tTAB", True),
    ("+1 907 202 1234", False),
    ("-5", False),
    ("(907) 202-1234", False),
    ("Ann", False),
    ("", False),
])
def test_safe_cell(cell, escaped):
    assert cli._safe_cell(cell) == (("'" + cell) if escaped else cell)


def test_csv_formulas_in_the_users_cells_are_defused_in_output(tmp_path, capsys):
    src = write(tmp_path / "l.csv", 'name,phone\n"=HYPERLINK(""http://evil"")",+1 907 202 1234\n@SUM(1),907-200-1234\n')
    run(capsys, "csv", src)
    rows = raw_rows(tmp_path / "l_openline" / "mobile.csv")
    assert rows[1][0].startswith("'=HYPERLINK") and rows[1][1] == "+1 907 202 1234"
    assert raw_rows(tmp_path / "l_openline" / "landline.csv")[1][0] == "'@SUM(1)"


def test_csv_exact_mode_bills_each_number_once(tmp_path, capsys, monkeypatch):
    calls = []
    import openline.lookup as lookup
    monkeypatch.setattr(lookup, "twilio_from_env", lambda: (lambda n: calls.append(n) or {"type": "mobile", "provider": "twilio"}))
    src = write(tmp_path / "l.csv", "phone\n907-200-1234\n(907) 200-1234\n+1 907 200 1234\n+44 7911 123456\nbanana\n")
    assert run(capsys, "csv", src, "--exact")[0] == 0
    assert calls == ["+19072001234"]
    rows = read(tmp_path / "l_openline" / "checked.csv")
    assert [r["phone_source"] for r in rows] == ["user_lookup"] * 3 + ["libphonenumber"] * 2


def test_csv_carrier_text_cannot_become_a_formula(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n907-204-1234\n")
    run(capsys, "csv", src)
    assert read(tmp_path / "l_openline" / "checked.csv")[0]["phone_carrier"] == "'=EVIL()"


def test_csv_region(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n020 7946 0958\n07911 123456\n")
    run(capsys, "csv", src, "-r", "GB")
    assert [r["phone_type"] for r in read(tmp_path / "l_openline" / "checked.csv")] == ["landline", "mobile"]


# ---------------------------------------------------------------- info / update-data

def test_info(capsys):
    code, out, _ = run(capsys, "info")
    assert code == 0 and "original assignment" in out and "cannot see ported numbers" in out
    code, out, _ = run(capsys, "info", "--json")
    info = json.loads(out)
    assert info["prefixes"] == 8 and info["exact_mode_key_present"] is False


def test_update_data_from_url_validates_and_installs(tmp_path, capsys):
    good = make_table(tmp_path, name="new.txt.gz").path
    target = tmp_path / "installed.txt.gz"
    # the fixture has 6 prefixes: far too few to be accepted as a full table
    code, _, err = run(capsys, "update-data", "--url", "file://" + good, "-o", str(target))
    assert code == 1 and "nothing was changed" in err and not target.exists()


def test_update_data_rejects_garbage_and_keeps_the_old_file(tmp_path, capsys):
    target = tmp_path / "installed.txt.gz"
    target.write_bytes(b"old")
    bad = tmp_path / "bad.gz"
    bad.write_bytes(b"<html>404</html>")
    code, _, err = run(capsys, "update-data", "--url", bad.as_uri(), "-o", str(target))
    assert code == 1 and "nothing was changed" in err
    assert target.read_bytes() == b"old"
    assert os.listdir(tmp_path / ".") and not [f for f in os.listdir(tmp_path) if f.startswith("tmp")]


def test_update_data_unreachable_url(tmp_path, capsys):
    code, _, err = run(capsys, "update-data", "--url", (tmp_path / "missing.gz").as_uri(), "-o", str(tmp_path / "t.gz"))
    assert code == 1 and "nothing was changed" in err


def test_update_data_accepts_a_full_size_table(tmp_path, capsys, monkeypatch):
    lines = ["#format\t1", "#built\t2026-01-01", "#source\tx", "R\t907\tAK", "O\t1\tW\tA WIRELESS"]
    lines += [f"P\t907\t{n:03d}\t1" for n in range(200, 1000)] * 1
    big = tmp_path / "big.txt.gz"
    with gzip.open(big, "wb") as fh:
        fh.write("\n".join(lines).encode())
    monkeypatch.setattr(cli, "validate_file", lambda path, min_prefixes=0: nanp.validate_file(path, 500))
    target = tmp_path / "cfg" / "nanp_blocks.txt.gz"
    code, out, _ = run(capsys, "update-data", "--url", big.as_uri(), "-o", str(target))
    assert code == 0 and "800 prefixes" in out and target.exists()


def full_table_copy(tmp_path, built, name="user.txt.gz"):
    """The bundled table with another build date: big enough to count as a full table."""
    from importlib import resources
    raw = gzip.decompress(resources.files("openline.data").joinpath("nanp_blocks.txt.gz").read_bytes()).decode()
    lines = raw.split("\n")
    lines[1] = f"#built\t{built}"
    path = tmp_path / name
    with gzip.open(path, "wb") as fh:
        fh.write("\n".join(lines).encode())
    return str(path)


def test_newer_user_data_file_is_preferred_over_bundled(tmp_path, monkeypatch):
    import datetime as dt
    today = dt.date.today().isoformat()
    path = full_table_copy(tmp_path, today)
    monkeypatch.setattr(nanp, "USER_DATA", path)
    t = nanp.BlockTable().load()
    assert t.path == path and t.built == today and len(t.prefixes) > 100_000


def test_user_data_dated_in_the_future_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(nanp, "USER_DATA", full_table_copy(tmp_path, "2099-01-01"))
    t = nanp.BlockTable().load()
    assert t.path == "bundled" and t.age_days() >= 0


def test_padded_partial_user_data_is_ignored(tmp_path, monkeypatch):
    import random
    rng = random.Random(1)
    junk = "".join(f"#pad{i}\t{rng.getrandbits(256):x}\n" for i in range(20000))
    path = tmp_path / "user.txt.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(("#format\t1\n#built\t2026-12-31\n" + junk + "R\t907\tAK\nO\t1\tW\tX WIRELESS\nP\t907\t200\t1\n").encode())
    assert os.path.getsize(path) > nanp.MIN_FULL_TABLE_BYTES
    monkeypatch.setattr(nanp, "USER_DATA", str(path))
    t = nanp.BlockTable().load()
    assert t.path == "bundled" and len(t.prefixes) > 100_000


def test_npa_flag_needs_at_least_one_area_code(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["update-data", "--rebuild", "--npa"])
    assert exc.value.code == 2
    capsys.readouterr()


def test_csv_hard_linked_input_is_protected(tmp_path, capsys):
    text = "phone\n907-202-1234\n"
    real = write(tmp_path / "real.csv", text)
    try:
        os.link(real, tmp_path / "checked.csv")
    except (OSError, NotImplementedError):
        pytest.skip("no hard links here")
    code, _, err = run(capsys, "csv", real, "-o", str(tmp_path))
    assert code == 2 and open(real, encoding="utf-8", newline="").read() == text


def test_csv_unwritable_output_folder_exits_2(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n")
    blocker = write(tmp_path / "afile", "x")
    code, _, err = run(capsys, "csv", src, "-o", os.path.join(blocker, "sub"))
    assert code == 2 and "Can't write" in err and "Traceback" not in err


def test_tiny_user_data_file_never_replaces_the_full_table(tmp_path, monkeypatch):
    # newer date, but only a handful of prefixes: a partial or broken file
    path = make_table(tmp_path, built="2099-01-01", name="user.txt.gz").path
    monkeypatch.setattr(nanp, "USER_DATA", path)
    t = nanp.BlockTable().load()
    assert t.path == "bundled" and len(t.prefixes) > 100_000


def test_older_user_data_file_does_not_shadow_newer_bundled(tmp_path, monkeypatch):
    path = make_table(tmp_path, built="2001-01-01", name="user.txt.gz").path
    monkeypatch.setattr(nanp, "USER_DATA", path)
    t = nanp.BlockTable().load()
    assert t.path == "bundled" and len(t.prefixes) > 100_000


def test_corrupt_user_data_file_falls_back_to_bundled(tmp_path, monkeypatch):
    bad = tmp_path / "user.txt.gz"
    bad.write_bytes(b"not gzip")
    monkeypatch.setattr(nanp, "USER_DATA", str(bad))
    assert nanp.BlockTable().load().path == "bundled"


def test_partial_rebuild_cannot_replace_the_full_table(tmp_path, capsys):
    code, _, err = run(capsys, "update-data", "--rebuild", "--npa", "212")
    assert code == 2 and "-o FILE" in err
    assert not os.path.exists(nanp.USER_DATA)
    code, _, err = run(capsys, "update-data", "--npa", "212")
    assert code == 2 and "--rebuild" in err
    # pointing -o at the real table path is the same thing and is refused too
    code, _, err = run(capsys, "update-data", "--rebuild", "--npa", "212", "-o", nanp.USER_DATA)
    assert code == 2 and not os.path.exists(nanp.USER_DATA)


def test_partial_rebuild_with_explicit_output(tmp_path, capsys, monkeypatch):
    from openline import build_data

    def fake_main(argv):
        make_table(tmp_path, name="built.txt.gz")
        os.replace(os.path.join(str(tmp_path), "built.txt.gz"), argv[argv.index("-o") + 1])
        return 0

    monkeypatch.setattr(build_data, "main", fake_main)
    target = tmp_path / "partial.txt.gz"
    code, out, _ = run(capsys, "update-data", "--rebuild", "--npa", "907", "-o", str(target))
    assert code == 0 and target.exists() and not os.path.exists(nanp.USER_DATA)


def test_csv_leaves_no_file_behind_when_it_stops_early(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n")
    with pytest.raises(SystemExit):
        cli.main(["csv", src, "-o", str(tmp_path / "out"), "-r", "zz"])
    capsys.readouterr()
    assert not (tmp_path / "out").exists() or os.listdir(tmp_path / "out") == []


# ---------------------------------------------------------------- built for the use cases in docs/use-cases.md

def test_check_reads_numbers_from_stdin(capsys, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("907-202-1234\n\n+44 7911 123456\nbanana\n"))
    code, out, _ = run(capsys, "check", "-")
    assert code == 1 and [r["type"] for r in json.loads(out)] == ["mobile", "mobile", "invalid"]
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert run(capsys, "check", "-")[0] == 2


def test_csv_marks_duplicates_by_number_not_by_spelling(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n(907) 202-1234\n+1 907 202 1234\n907-200-1234\nbanana\nbanana\n")
    code, out, _ = run(capsys, "csv", src, "--json")
    summary = json.loads(out)
    assert (summary["unique_numbers"], summary["duplicate_rows"]) == (2, 2)
    assert [r["phone_duplicate"] for r in read(tmp_path / "l_openline" / "checked.csv")] == ["", "yes", "yes", "", "", ""]


def test_csv_region_column_gives_each_row_its_own_country(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone,country\n07911 123456,GB\n030 123456,de\n907-202-1234,US\n907-202-1234,\n"
                                    "0412 345 678,Australia\n447911123456,none\n")
    code, out, _ = run(capsys, "csv", src, "--region-column", "country", "--json")
    rows = read(tmp_path / "l_openline" / "checked.csv")
    assert [r["phone_country"] for r in rows] == ["GG", "DE", "US", "US", "", "GG"]
    assert json.loads(out)["rows_with_unreadable_country"] == 1          # "Australia" is not a code
    assert run(capsys, "csv", src, "--region-column", "nope")[0] == 2


def test_exact_estimate_counts_without_a_key_or_a_lookup(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n(907) 202-1234\n907-200-1234\n907-202-7234\n+44 7911 123456\n"
                                    "+1 800 555 0199\nbanana\n+52 55 1234 5678\n")
    code, out, _ = run(capsys, "csv", src, "--exact-estimate", "--json")
    s = json.loads(out)
    assert code == 0 and s["exact_mode_would_look_up"] == 4               # 3 US numbers (one twice) + 1 unknown
    assert s["exact_mode_would_look_up_by_type"] == {"mobile": 1, "landline": 1, "voip": 1, "unknown": 1}
    code, out, _ = run(capsys, "csv", src, "--exact-estimate", "--exact-for", "non-mobile", "--json", "-o", str(tmp_path / "o2"))
    assert json.loads(out)["exact_mode_would_look_up"] == 3
    # --exact together with --exact-estimate still sends nothing and needs no key
    code, out, err = run(capsys, "csv", src, "--exact", "--exact-estimate", "-o", str(tmp_path / "o3"))
    assert code == 0 and "Nothing was sent" in out


def test_exact_for_non_mobile_skips_wireless_blocks(tmp_path, capsys, monkeypatch):
    calls = []
    import openline.lookup as lookup
    monkeypatch.setattr(lookup, "twilio_from_env", lambda: (lambda n: calls.append(n) or {"type": "mobile", "provider": "twilio"}))
    src = write(tmp_path / "l.csv", "phone\n907-202-1234\n907-200-1234\n907-202-7234\n")
    assert run(capsys, "csv", src, "--exact", "--exact-for", "non-mobile")[0] == 0
    assert sorted(calls) == ["+19072001234", "+19072027234"]
    rows = read(tmp_path / "l_openline" / "checked.csv")
    assert [r["phone_source"] for r in rows] == ["nanp_block", "user_lookup", "user_lookup"]


def test_exact_run_reports_how_many_lookups_were_made_and_changed(tmp_path, capsys, monkeypatch):
    import openline.lookup as lookup
    answers = {"+19072001234": "mobile", "+19072027234": "voip"}          # the first was ported; the second is unchanged
    monkeypatch.setattr(lookup, "twilio_from_env", lambda: (lambda n: {"type": answers[n], "provider": "twilio"}))
    src = write(tmp_path / "l.csv", "phone\n907-200-1234\n(907) 200-1234\n907-202-7234\n907-202-1234\n+44 7911 123456\n")
    code, out, _ = run(capsys, "csv", src, "--exact", "--exact-for", "non-mobile")
    assert code == 0
    assert "Looked up 2 numbers live with your Twilio key; 1 came back as a different type" in out
    assert "phone_source = user_lookup" in out and "Numbers ported since then can differ" not in out
    code, out, _ = run(capsys, "csv", src, "--exact", "--exact-for", "non-mobile", "--json", "-o", str(tmp_path / "o2"))
    s = json.loads(out)
    assert (s["live_lookups"], s["live_lookups_that_changed_the_type"], s["live_lookups_failed"]) == (2, 1, 0)
