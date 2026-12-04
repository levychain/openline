"""Command line: openline check | csv | info | selftest | update-data | mcp"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
from collections import Counter

from . import __version__
from .checker import Checker, LineResult, normalise_region
from .nanp import USER_DATA, default_table, reset_default, validate_file

DATA_URL = "https://raw.githubusercontent.com/levychain/openline/main/src/openline/data/nanp_blocks.txt.gz"
ADDED = ["e164", "valid", "country", "type", "carrier", "source", "confidence", "reason"]
SPLITS = ("mobile", "landline", "invalid", "other")


def _checker(args) -> Checker:
    lookup = None
    if getattr(args, "exact", False) and not getattr(args, "exact_estimate", False):
        from .lookup import LookupNotConfigured, twilio_from_env
        try:
            lookup = twilio_from_env()
        except LookupNotConfigured as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(2)
    try:
        return Checker(args.region, lookup=lookup, exact_for=getattr(args, "exact_for", "all"))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)


def _line(r: LineResult) -> str:
    who = f"  {r.carrier}" if r.carrier else ""
    shown = r.e164 or r.input or "(empty)"
    conf = f" {r.confidence:.2f}" if r.type not in ("invalid", "unknown") else ""
    return f"{shown}: {r.type}{conf} [{r.source}: {r.reason}]{who}"


def cmd_check(args) -> int:
    checker = _checker(args)
    numbers = list(args.numbers)
    if numbers == ["-"]:                                # one number per line on stdin: pbpaste | openline check -
        numbers = [line.rstrip("\r\n") for line in sys.stdin if line.strip()]
        if not numbers:
            print("Nothing on stdin.", file=sys.stderr)
            return 2
    results = [checker.check(n) for n in numbers]
    if args.json or not sys.stdout.isatty():           # piped output (an agent, a script) is always JSON
        print(json.dumps([r.to_dict() for r in results] if len(results) > 1 else results[0].to_dict(), indent=2))
    else:
        for r in results:
            print(_line(r))
    return 0 if all(r.valid for r in results) else 1


class CsvProblem(Exception):
    pass


def _read_csv(path: str) -> tuple[list[str], list[list[str]]]:
    """Read a CSV the way Excel and CRMs export them (UTF-8, UTF-16, Windows-1252; comma, semicolon or tab).

    Returns (header, rows) as plain lists, so duplicate header names and ragged rows lose nothing.
    """
    raw = open(path, "rb").read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    first = text.split("\n", 1)[0]
    delim = max(",;\t", key=first.count) if first.count(";") or first.count("\t") else ","
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    except csv.Error as exc:
        raise CsvProblem(f"Couldn't read {path} as CSV: {exc}") from exc
    rows = [r for r in rows if r]                      # blank lines carry nothing
    if not rows:
        return [], []
    header, body = rows[0], rows[1:]
    width = max([len(header)] + [len(r) for r in body])
    # Cells past the last header get a column of their own instead of being dropped.
    header = header + [f"extra_{i}" for i in range(1, width - len(header) + 1)]
    body = [r + [""] * (width - len(r)) for r in body]
    return header, body


_PLAIN_NUMBER = re.compile(r"^(?:\+[\d\s().\-]+|-\d+(?:[.,]\d+)?)$")   # +1 907 202 1234, -5, -2.50


def _safe_cell(value):
    """Stop spreadsheet apps from running a cell as a formula (CSV injection).

    A cell that starts with = or @, or with + or - followed by anything other than a plain
    number, gets a leading apostrophe. Phone numbers like +1 907 202 1234 are left alone.
    """
    if not isinstance(value, str) or not value:
        return value
    first = value[0]
    if first in ("=", "@", "\t", "\r") or (first in "+-" and not _PLAIN_NUMBER.match(value)):
        return "'" + value
    return value


def _header_tokens(name: str) -> list[str]:
    name = name or ""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)          # WorkPhone -> Work Phone
    return [t for t in re.split(r"[^a-z]+", (spaced + " " + name).lower()) if t]


_PHONE_WORDS = {"phone", "mobile", "cell", "cellphone", "cellular", "tel", "telephone", "whatsapp", "sms",
                "telefon", "telefono", "movil", "handy", "landline", "fax"}


def _looks_like_phone_header(name: str) -> bool:
    tokens = _header_tokens(name)
    if any(t in _PHONE_WORDS or t.endswith("phone") for t in tokens):
        return True
    # "Contact Number" yes, "Account Number" / "Order Number" no
    return "number" in tokens and any(t in ("contact", "work", "home", "primary", "direct", "office") for t in tokens)


def _number_like_share(rows: list[list[str]], idx: int) -> float:
    cells = [r[idx].strip() for r in rows[:500] if r[idx].strip()]
    if not cells:
        return 0.0
    good = sum(1 for c in cells if 7 <= sum(ch.isdigit() for ch in c) <= 15)
    return good / len(cells)


def find_phone_column(header: list[str], rows: list[list[str]]) -> int | None:
    """Index of the phone column: a header that names a phone AND cells that look like phone numbers."""
    named = [i for i, h in enumerate(header) if _looks_like_phone_header(h)]
    if not named:
        return None
    if not rows:
        return named[0] if len(named) == 1 else None
    best = max(named, key=lambda i: _number_like_share(rows, i))
    return best if _number_like_share(rows, best) >= 0.5 else None


def cmd_csv(args) -> int:
    if not os.path.isfile(args.input):
        print(f"No such file: {args.input}", file=sys.stderr)
        return 2
    base = os.path.splitext(os.path.basename(args.input))[0]
    out_dir = args.output_dir or os.path.join(os.path.dirname(os.path.abspath(args.input)), base + "_openline")
    outputs = {name: os.path.join(out_dir, name + ".csv") for name in ("checked",) + SPLITS}
    src = os.path.realpath(args.input)

    def same_file(p: str) -> bool:           # same path, a symlink to it, or a hard link to it
        try:
            return os.path.realpath(p) == src or (os.path.exists(p) and os.path.samefile(p, args.input))
        except OSError:
            return False

    if any(same_file(p) for p in outputs.values()):
        print(f"That would overwrite your input file ({args.input}). Pick another folder with -o.", file=sys.stderr)
        return 2
    try:
        header, rows = _read_csv(args.input)
    except CsvProblem as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not header:
        print("That file has no header row.", file=sys.stderr)
        return 2
    if args.column:
        matches = [i for i, h in enumerate(header) if h == args.column]
        if not matches and args.column.isdigit() and 1 <= int(args.column) <= len(header):
            matches = [int(args.column) - 1]
        col = matches[0] if matches else None
    else:
        col = find_phone_column(header, rows)
    if col is None:
        print(f"Couldn't tell which column holds the phone numbers. Columns: {header}\n"
              "Pick one with -c NAME (or -c 2 for the second column).", file=sys.stderr)
        return 2
    region_col = None
    if args.region_column:
        hits = [i for i, h in enumerate(header) if h == args.region_column]
        if not hits:
            print(f"No column named '{args.region_column}'. Columns: {header}", file=sys.stderr)
            return 2
        region_col = hits[0]
    checker = _checker(args)
    taken = set(header)
    names = [("phone_" + a if "phone_" + a not in taken else "openline_" + a) for a in ADDED + ["duplicate"]]
    out_header = header + names
    try:
        os.makedirs(out_dir, exist_ok=True)
        fd, probe = tempfile.mkstemp(dir=out_dir)      # can we write here? (and leave nothing behind)
        os.close(fd)
        os.unlink(probe)
    except OSError as exc:
        print(f"Can't write to {out_dir}: {exc}. Pick another folder with -o.", file=sys.stderr)
        return 2
    cache: dict[tuple, LineResult] = {}
    seen: set[str] = set()
    duplicates = bad_regions = 0
    would_send: dict[str, str] = {}
    counts: Counter[str] = Counter()
    buckets: dict[str, list[list]] = {s: [] for s in SPLITS}
    checked: list[list] = []
    for row in rows:
        cell = row[col]
        region = None
        if region_col is not None and row[region_col].strip():
            try:                                        # a row's own country, when the list has one
                region = normalise_region(row[region_col]) or "none"
            except ValueError:
                bad_regions += 1                        # not a country code: fall back to the default
        if (cell, region) not in cache:
            cache[(cell, region)] = checker.check(cell, region)
        r = cache[(cell, region)]
        d = r.to_dict()
        repeat = bool(r.e164) and r.e164 in seen        # same number as an earlier row, however it was written
        if r.e164:
            seen.add(r.e164)
        duplicates += repeat
        if checker.wants_lookup(r):
            would_send[r.e164] = r.type
        new = ([_safe_cell(c) for c in row] + [("" if d[a] is None else _safe_cell(d[a])) for a in ADDED]
               + ["yes" if repeat else ""])
        checked.append(new)
        counts[r.type] += 1
        buckets[r.type if r.type in ("mobile", "landline", "invalid") else "other"].append(new)

    def dump(name: str, data: list[list]) -> None:
        with open(outputs[name], "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow([_safe_cell(h) for h in out_header])
            w.writerows(data)

    dump("checked", checked)
    for s in SPLITS:
        dump(s, buckets[s])
    summary = {"rows": len(rows), "column": header[col], "counts": dict(counts), "unique_numbers": len(seen),
               "duplicate_rows": duplicates, "folder": out_dir,
               "files": ["checked.csv"] + [s + ".csv" for s in SPLITS]}
    if bad_regions:
        summary["rows_with_unreadable_country"] = bad_regions
    if checker.lookup:
        summary["live_lookups"] = checker.lookups_made
        summary["live_lookups_that_changed_the_type"] = checker.lookups_changed
        summary["live_lookups_failed"] = checker.lookups_failed
    if args.exact_estimate:
        summary["exact_mode_would_look_up"] = len(would_send)
        summary["exact_mode_would_look_up_by_type"] = dict(Counter(would_send.values()))
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Checked {len(rows):,} rows from column '{header[col]}': "
              + ", ".join(f"{n:,} {t}" for t, n in counts.most_common()))
        print(f"Wrote checked.csv, mobile.csv, landline.csv, invalid.csv and other.csv to {out_dir}")
        if duplicates:
            print(f"{duplicates:,} rows repeat a number from an earlier row (marked in the phone_duplicate column).")
        if bad_regions:
            print(f"{bad_regions:,} rows had a country that isn't a two-letter code; the default was used for them.")
        if args.exact_estimate:
            by = ", ".join(f"{n:,} {t}" for t, n in Counter(would_send.values()).most_common())
            print(f"Exact mode would look up {len(would_send):,} numbers with your Twilio key ({by or 'none'}). "
                  "Nothing was sent.")
        if checker.lookup:
            print(f"Looked up {checker.lookups_made:,} numbers live with your Twilio key; "
                  f"{checker.lookups_changed:,} came back as a different type than the free data said."
                  + (f" {checker.lookups_failed:,} lookups failed and kept the free answer." if checker.lookups_failed else ""))
            print("Rows with phone_source = user_lookup are live answers. The rest show who the number was "
                  "first assigned to.")
        elif counts["mobile"] + counts["landline"] + counts["voip"]:
            print("US and Canada answers show who the number was first assigned to. Numbers ported "
                  "since then can differ; see `openline info`.")
    return 0


def cmd_info(args) -> int:
    info = default_table().info()
    info["version"] = __version__
    info["exact_mode_key_present"] = bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN"))
    if args.json:
        print(json.dumps(info, indent=2))
        return 0
    print(f"openline {__version__}")
    print(f"US/Canada block table: {info['prefixes']:,} prefixes, {info['companies']:,} companies, "
          f"{info['area_codes']} area codes, built {info['built']} ({info['age_days']} days ago), from {info['path']}")
    print(f"  source: {info['source']}")
    for k in ("nanpa_check", "cnac_check"):
        if info[k]:
            print(f"  {k}: {info[k]}")
    print("  This table is the original assignment of each block. It cannot see ported numbers.")
    print(f"Exact mode (your own Twilio key): {'key found; use --exact' if info['exact_mode_key_present'] else 'off'}")
    return 0


def cmd_update_data(args) -> int:
    if args.npa and not args.rebuild:
        print("--npa only works with --rebuild.", file=sys.stderr)
        return 2
    if args.npa and (not args.output or os.path.realpath(args.output) == os.path.realpath(USER_DATA)):
        print("A table with only some area codes would replace your full one and turn every other "
              "US/Canada number into `unknown`.\nWrite it somewhere else with -o FILE.", file=sys.stderr)
        return 2
    target = args.output or USER_DATA
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".gz", dir=os.path.dirname(os.path.abspath(target)))
    os.close(fd)
    try:
        if args.rebuild:
            from . import build_data
            argv = ["-o", tmp]
            if args.npa:
                argv += ["--npa", *args.npa]
            build_data.main(argv)
        else:
            url = args.url or os.environ.get("OPENLINE_DATA_URL") or DATA_URL
            print(f"Downloading {url}", file=sys.stderr)
            req = urllib.request.Request(url, headers={"User-Agent": "openline"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as fh:
                shutil.copyfileobj(resp, fh)
        try:
            # A partial table (--npa, always with -o) is the only one allowed to be small.
            table = validate_file(tmp, min_prefixes=1 if args.npa else 100_000)
        except Exception as exc:
            print(f"The new file doesn't look right, so nothing was changed: {exc}", file=sys.stderr)
            return 1
        os.replace(tmp, target)
    except OSError as exc:
        print(f"Couldn't update the data, so nothing was changed: {exc}", file=sys.stderr)
        return 1
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    reset_default()
    print(f"Block table updated: {len(table.prefixes):,} prefixes, built {table.built} -> {target}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="openline",
                                description="Free phone line-type checker: mobile, landline or VoIP. Runs on your machine.")
    p.add_argument("--version", action="version", version=f"openline {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("-r", "--region", default=os.environ.get("OPENLINE_REGION", "US"),
                        help="country to assume for numbers with no country code (default US; env OPENLINE_REGION). "
                             "'none' = every number carries its country code, with or without a plus")
        sp.add_argument("--exact", action="store_true",
                        help="also ask Twilio Lookup, with YOUR key (TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN), about "
                             "US/Canada and unknown numbers. Sends those numbers to Twilio and Twilio bills you.")
        sp.add_argument("--exact-for", choices=["all", "non-mobile"], default="all",
                        help="with --exact: 'non-mobile' skips numbers in wireless-carrier blocks and only "
                             "confirms landline, VoIP and unknown answers (fewer paid lookups)")

    c = sub.add_parser("check", help="check one or more numbers")
    c.add_argument("numbers", nargs="+", help="numbers to check, or - to read one per line from stdin")
    c.add_argument("--json", action="store_true", help="print full JSON results")
    common(c)
    c.set_defaults(func=cmd_check)

    b = sub.add_parser("csv", help="check a CSV: adds columns and writes mobile / landline / invalid / other files")
    b.add_argument("input")
    b.add_argument("-c", "--column", help="the phone column, by name or position (default: found from the header and cells)")
    b.add_argument("-o", "--output-dir", help="folder for the new files (default: <input name>_openline next to the input)")
    b.add_argument("--json", action="store_true", help="print the summary as JSON")
    b.add_argument("--region-column", metavar="NAME",
                   help="a column holding each row's two-letter country, used for that row's numbers with no country code")
    b.add_argument("--exact-estimate", action="store_true",
                   help="count how many numbers --exact would send to Twilio, without sending anything (no key needed)")
    common(b)
    b.set_defaults(func=cmd_csv)

    i = sub.add_parser("info", help="show the data version, its sources and its limits")
    i.add_argument("--json", action="store_true")
    i.set_defaults(func=cmd_info)

    st = sub.add_parser("selftest", help="end-to-end check of everything an agent uses, in this environment")
    st.set_defaults(func=lambda a: __import__("openline.selftest", fromlist=["main"]).main())

    u = sub.add_parser("update-data", help="refresh the US/Canada block table")
    u.add_argument("--rebuild", action="store_true",
                   help="rebuild from the public sources instead of downloading the prebuilt file (slow: ~460 requests)")
    u.add_argument("--npa", nargs="+", help="with --rebuild: only these area codes (for testing; needs -o)")
    u.add_argument("--url", help="download from here instead (env OPENLINE_DATA_URL)")
    u.add_argument("-o", "--output", help=f"write here instead of {USER_DATA}")
    u.set_defaults(func=cmd_update_data)

    m = sub.add_parser("mcp", help="run the MCP server over stdio (for AI agents)")
    m.set_defaults(func=lambda a: __import__("openline.mcp_server", fromlist=["main"]).main() or 0)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
