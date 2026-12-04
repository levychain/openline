"""Build the US/Canada/Caribbean block table (data/nanp_blocks.txt.gz).

Sources (all free and public, see docs/data-sources.md):
  1. localcallingguide.com XML query interface (xmlprefix.php?npa=NPA&blocks=1): every
     NPA-NXX and thousands block with the assigned company (OCN) and company type
     (I = incumbent wireline, C = competitive carrier, W = wireless).
  2. NANPA "Central Office Code Assignments, utilized, all states" (official, US):
     used only to cross-check source 1. The agreement rate is written to the header.
  3. CNAC "CO Code Status" (official, Canada): same cross-check for Canada.

Stdlib only. Polite: one request at a time, a pause between requests, gzip, and a local
cache so a re-run downloads nothing twice.

    python -m openline.build_data                 # everything (about 460 requests, ~40 minutes)
    python -m openline.build_data --npa 907 212   # just these area codes (for testing)

Users normally run this through `openline update-data --rebuild`.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import html
import io
import os
import re
import sys
import time
import urllib.request
import zipfile

LCG = "https://localcallingguide.com/"
NANPA_URL = "https://reports.nanpa.com/public/CoCodeAssignment_Utilized_AllStates_Public.zip"
CNAC_URL = "https://www.cnac.ca/data/COCodeStatus_ALL.zip"
UA = "nanp-data-builder (python-urllib)"
CACHE_DAYS = 7           # downloads older than this are fetched again
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "data", "nanp_blocks.txt.gz")
DEFAULT_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
                             "openline", "nanp")

_REC = re.compile(r"<prefixdata>(.*?)</prefixdata>", re.S)
_NPA = re.compile(r"<npadata>(.*?)</npadata>", re.S)


def fetch(url: str, timeout: float = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return raw


def cached(url: str, path: str, pause: float, log) -> bytes:
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_DAYS * 86400
    if fresh and os.path.getsize(path) > 0:      # an old download would give old data a new build date
        return open(path, "rb").read()
    for attempt in range(4):
        try:
            raw = fetch(url)
            break
        except Exception as exc:  # network hiccup: wait and retry
            log(f"  retry {url}: {exc}")
            time.sleep(5 * (attempt + 1))
    else:
        raise SystemExit(f"could not download {url}")
    with open(path + ".part", "wb") as fh:
        fh.write(raw)
    os.replace(path + ".part", path)
    time.sleep(pause)
    return raw


def field(rec: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", rec, re.S)
    return html.unescape(m.group(1)).strip() if m else ""


def parse_prefixes(xml: str):
    """Yield (npa, nxx, x, ocn, ctype, name, region, discdate) per record. x is 'A' or a digit."""
    for rec in _REC.findall(xml):
        yield (field(rec, "npa"), field(rec, "nxx"), field(rec, "x") or "A", field(rec, "ocn"),
               field(rec, "company-type"), field(rec, "company-name"), field(rec, "region"),
               field(rec, "discdate"), field(rec, "effdate"))


def build(npas: list[str] | None, cache: str, pause: float, log=print):
    os.makedirs(cache, exist_ok=True)
    today = dt.date.today().isoformat()
    listing = cached(LCG + "xmllistnpa.php", os.path.join(cache, "npas.xml"), pause, log).decode("utf-8", "replace")
    regions = {field(r, "npa"): field(r, "region") for r in _NPA.findall(listing)}
    wanted = sorted(npas or regions)
    ocns: dict[str, tuple[str, str]] = {}
    codes: dict[tuple[str, str], dict[str, str]] = {}   # (npa, nxx) -> {x: ocn}
    for i, npa in enumerate(wanted, 1):
        xml = cached(f"{LCG}xmlprefix.php?npa={npa}&blocks=1", os.path.join(cache, f"npa_{npa}.xml"), pause, log)
        n = 0
        for npa_, nxx, x, ocn, ctype, name, region, disc, eff in parse_prefixes(xml.decode("utf-8", "replace")):
            if not (npa_.isdigit() and len(nxx) == 3 and nxx.isdigit() and ocn):
                continue
            if disc and disc <= today:          # disconnected block
                continue
            if x != "A" and not (len(x) == 1 and x.isdigit()):
                continue
            ocns.setdefault(ocn, (ctype or "?", name))
            codes.setdefault((npa_, nxx), {})[x] = ocn
            n += 1
        log(f"[{i}/{len(wanted)}] {npa} {regions.get(npa, '?')}: {n} records")
    return regions, ocns, codes


def nanpa_check(codes, cache: str, pause: float, log, missing_out: list | None = None,
                official: set | None = None) -> str:
    """Share of official US NPA-NXX assignments whose code holder matches ours.
    Officially assigned prefixes we don't have are appended to missing_out as (npa, nxx, ocn, company)."""
    try:
        raw = cached(NANPA_URL, os.path.join(cache, "nanpa_utilized.zip"), pause, log)
        z = zipfile.ZipFile(io.BytesIO(raw))
        text = z.read(z.namelist()[0]).decode("latin-1")
    except Exception as exc:
        return f"nanpa_check\tskipped ({exc})"
    lines = text.splitlines()
    stamp = lines[0].split("File Updated")[-1].strip() if "File Updated" in lines[0] else "?"
    seen = same = missing = 0
    have = {k[0] for k in codes}
    for line in lines[1:]:
        p = [c.strip() for c in line.split("\t")]
        if len(p) < 7 or "-" not in p[1] or not p[2] or p[6] != "AS":
            continue
        npa, nxx = p[1].split("-")
        if official is not None:
            official.add(npa)
        mine = codes.get((npa, nxx))
        if mine is None:
            if npa in have:
                missing += 1
                seen += 1
                if missing_out is not None:
                    missing_out.append((npa, nxx, p[2], p[3].strip('"').strip()))
            continue
        seen += 1
        same += p[2] in set(mine.values())
    if not seen:
        return "nanpa_check\tno overlap"
    return (f"nanpa_check\tfile updated {stamp}; {seen} assigned US codes compared; "
            f"{same / seen:.4f} have the official code holder among our holders; {missing} missing from ours")


def cnac_check(codes, cache: str, pause: float, log, missing_out: list | None = None,
               official: set | None = None) -> str:
    try:
        raw = cached(CNAC_URL, os.path.join(cache, "cnac.zip"), pause, log)
        z = zipfile.ZipFile(io.BytesIO(raw))
        text = z.read(z.namelist()[0]).decode("latin-1")
    except Exception as exc:
        return f"cnac_check\tskipped ({exc})"
    seen = same = missing = 0
    have = {k[0] for k in codes}
    stamp = "?"
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 10 and not row[0] and row[9]:
            stamp = row[9]
        if len(row) >= 8 and row[0].isdigit() and row[2] == "Assigned" and row[7] and row[0] in have:
            # assigned but not in service yet: never call it "not assigned"
            if codes.get((row[0], row[1])) is None and missing_out is not None:
                missing_out.append((row[0], row[1], row[7].strip(), row[6].strip()))
            continue
        if len(row) < 8 or not row[0].isdigit() or row[2] != "In Service" or not row[7]:
            continue
        mine = codes.get((row[0], row[1]))
        if row[0] not in have:
            continue
        if official is not None:
            official.add(row[0])
        seen += 1
        if mine is None:
            missing += 1
            if missing_out is not None:
                missing_out.append((row[0], row[1], row[7].strip(), row[6].strip()))
        else:
            same += row[7].strip() in set(mine.values())
    if not seen:
        return "cnac_check\tno overlap"
    return (f"cnac_check\tfile dated {stamp}; {seen} in-service Canadian codes compared; "
            f"{same / seen:.4f} have the official code holder among our holders; {missing} missing from ours")


def write(out: str, regions, ocns, codes, checks: list[str]) -> int:
    """Format (tab separated, gzip):
         #key<TAB>value            header
         R npa region              area code -> state / province / country code
         O ocn type name           company table (type I, C, W or ?)
         P npa nxx ocn             whole prefix belongs to one company (no thousands-block pooling)
         B npa nxx o0,o1,...,o9    pooled prefix: holder of each thousands block, empty = not assigned
    """
    buf = io.StringIO()
    buf.write(f"#format\t1\n#built\t{dt.date.today().isoformat()}\n")
    buf.write("#source\tlocalcallingguide.com xmlprefix (blocks=1); cross-checked with NANPA and CNAC public reports\n")
    for c in checks:
        buf.write(f"#{c}\n")
    have = {k[0] for k in codes}
    for npa in sorted(regions):
        if npa in have:
            buf.write(f"R\t{npa}\t{regions[npa]}\n")
    used = {o for blocks in codes.values() for o in blocks.values()}
    for ocn in sorted(used):
        ctype, name = ocns[ocn]
        buf.write(f"O\t{ocn}\t{ctype}\t{name}\n")
    n = 0
    for (npa, nxx) in sorted(codes):
        blocks = codes[(npa, nxx)]
        digits = [blocks.get(str(d), "") for d in range(10)]
        if all(digits) and len(set(digits)) == 1:      # every block has the same holder
            buf.write(f"P\t{npa}\t{nxx}\t{digits[0]}\n")
        elif any(digits):                              # pooled: a holder per block, empty = in the pool
            buf.write(f"B\t{npa}\t{nxx}\t{','.join(digits)}\n")
        elif blocks.get("A"):                          # not pooled: one holder for the whole prefix
            buf.write(f"P\t{npa}\t{nxx}\t{blocks['A']}\n")
        else:
            continue
        n += 1
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as raw:                  # mtime=0 keeps the file byte-stable between runs
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as gz:
            gz.write(buf.getvalue().encode("utf-8"))
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--npa", nargs="*", help="only these area codes (default: all)")
    ap.add_argument("--cache", default=DEFAULT_CACHE, help="download cache folder (delete it to force fresh downloads)")
    ap.add_argument("--pause", type=float, default=1.5, help="seconds between requests")
    ap.add_argument("-o", "--output", default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    log = lambda m: print(m, file=sys.stderr, flush=True)
    regions, ocns, codes = build(args.npa, args.cache, args.pause, log)
    missing: list = []
    official: set = set()        # area codes that appear in the official prefix reports
    checks = [nanpa_check(codes, args.cache, args.pause, log, missing, official),
              cnac_check(codes, args.cache, args.pause, log, missing, official)]
    # Never call an officially assigned prefix "not assigned": add the ones the main source lacks,
    # with the official holder. Its kind is known only if the main source lists that company elsewhere.
    official_npas = sorted({m for m in official if m in {k[0] for k in codes}})
    checks.append("official_npas\t" + ",".join(official_npas))
    for npa, nxx, ocn, company in missing:
        ocns.setdefault(ocn, ("?", company))
        codes.setdefault((npa, nxx), {"A": ocn})
    checks.append(f"added_from_official\t{len(missing)} officially assigned prefixes missing from the main source were added")
    n = write(args.output, regions, ocns, codes, checks)
    for c in checks:
        log(c)
    log(f"wrote {n:,} prefixes, {len(ocns):,} companies -> {args.output} ({os.path.getsize(args.output):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
