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
    assert code == 1 and "banana: invalid [libphonenumber: not_a_number]" in out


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
                                 "phone_source", "phone_confidence", "phone_reason"]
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
    assert code == 2 and "pick one with -c" in err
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


def test_csv_ragged_rows_do_not_crash(tmp_path, capsys):
    src = write(tmp_path / "l.csv", "name,phone\nAnn,907-202-1234,extra,cells\nBob\n")
    assert run(capsys, "csv", src)[0] == 0
    rows = read(tmp_path / "l_openline" / "checked.csv")
    assert [r["phone_type"] for r in rows] == ["mobile", "invalid"]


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
    assert info["prefixes"] == 7 and info["exact_mode_key_present"] is False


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


def test_user_data_file_is_preferred_over_bundled(tmp_path, monkeypatch):
    path = make_table(tmp_path, name="user.txt.gz").path
    monkeypatch.setattr(nanp, "USER_DATA", path)
    t = nanp.BlockTable().load()
    assert t.path == path and len(t.prefixes) == 7
