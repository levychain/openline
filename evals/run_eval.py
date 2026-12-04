#!/usr/bin/env python3
"""Score openline against evals/dataset.csv and write evals/report.md.

    python evals/run_eval.py            # rewrite evals/report.md
    python evals/run_eval.py --check    # don't write; exit 1 if a score falls under its floor (CI)

The block table's age is pinned to 0 days for the run, so "nobody holds this prefix" answers
score the same on any day. Offline.
"""

from __future__ import annotations

import csv
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import phonenumbers  # noqa: E402
from phonenumbers import PhoneNumberType as T  # noqa: E402

import openline  # noqa: E402
from openline.checker import Checker, company_answer  # noqa: E402
from openline.nanp import BlockTable  # noqa: E402

CLASSES = ["mobile", "landline", "voip", "toll_free", "premium", "unknown", "invalid"]

# Floors for --check. Set a little under what the committed report shows, so a real
# regression fails CI but a libphonenumber metadata update does not.
FLOORS = {
    ("nanp_official", "mobile", "f1"): 0.95,
    ("nanp_official", "landline", "f1"): 0.95,
    ("nanp_official", "voip", "f1"): 0.90,
    ("intl_plan", "mobile", "f1"): 0.95,
    ("intl_plan", "landline", "f1"): 0.95,
    ("intl_examples", "mobile", "recall"): 0.99,
    ("intl_examples", "landline", "recall"): 0.99,
}


def load():
    with open(os.path.join(HERE, "dataset.csv"), encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def bundled_table() -> BlockTable:
    """Always the table shipped in the package, never a user's ~/.config copy."""
    from importlib import resources
    path = str(resources.files("openline.data").joinpath("nanp_blocks.txt.gz"))
    table = BlockTable(path).load()
    table.age_days = lambda today=None: 0
    return table


def score(pairs):
    """pairs: list of (expected, got). Returns per-class stats, coverage, accuracy, confusion."""
    conf = defaultdict(Counter)
    for exp, got in pairs:
        conf[exp][got] += 1
    stats = {}
    for c in CLASSES:
        tp = conf[c][c]
        fn = sum(conf[c].values()) - tp
        fp = sum(conf[e][c] for e in conf if e != c)
        if tp + fn + fp == 0:
            continue
        p = tp / (tp + fp) if tp + fp else None
        r = tp / (tp + fn) if tp + fn else None
        f1 = 2 * p * r / (p + r) if p and r else (0.0 if (p is not None and r is not None) else None)
        answered = sum(v for g, v in conf[c].items() if g != "unknown")
        stats[c] = {"n": tp + fn, "precision": p, "recall": r, "f1": f1,
                    "recall_excluding_unknown": (tp / answered) if answered else None}
    total = len(pairs)
    expected_known = [(e, g) for e, g in pairs if e != "unknown"]
    coverage = sum(1 for e, g in expected_known if g != "unknown") / len(expected_known) if expected_known else None
    accuracy = sum(1 for e, g in pairs if e == g) / total if total else None
    return stats, coverage, accuracy, conf


def fmt(x):
    return "n/a" if x is None else f"{x:.3f}"


def table_md(stats):
    lines = ["| class | n | precision | recall | F1 |", "| --- | ---: | ---: | ---: | ---: |"]
    for c in CLASSES:
        if c in stats:
            s = stats[c]
            lines.append(f"| {c} | {s['n']:,} | {fmt(s['precision'])} | {fmt(s['recall'])} | {fmt(s['f1'])} |")
    return "\n".join(lines)


def confusion_md(conf):
    cols = [c for c in CLASSES if any(conf[e][c] for e in conf)]
    lines = ["| expected ↓ / got → | " + " | ".join(cols) + " |", "| --- |" + " ---: |" * len(cols)]
    for e in CLASSES:
        if e in conf and sum(conf[e].values()):
            lines.append(f"| **{e}** | " + " | ".join(f"{conf[e][c]:,}" if conf[e][c] else "·" for c in cols) + " |")
    return "\n".join(lines)


def number_space(table):
    """Share of assigned US/Canada thousands blocks behind each kind of answer, and how much the eval scores."""
    sys.path.insert(0, HERE)
    from company_labels import label_for
    paths = Counter()
    labelled = Counter()
    labelled_whole = Counter()
    empty = 0
    for entry in table.prefixes.values():
        pooled = "," in entry
        holders = entry.split(",") if pooled else [entry] * 10
        for ocn in holders:
            if not ocn:
                empty += 1
                continue
            ctype, name = table.ocns.get(ocn, ("?", ""))
            reason = company_answer(ctype, name)[2]
            paths[reason] += 1
            if label_for(name):
                labelled[reason] += 1
                if not pooled:
                    labelled_whole[reason] += 1
    return paths, labelled, labelled_whole, empty


def mixed_countries():
    """Countries where libphonenumber can't separate mobile from landline (outside +1)."""
    out = []
    for region in sorted(phonenumbers.SUPPORTED_REGIONS):
        num = phonenumbers.example_number_for_type(region, T.MOBILE)
        if num is not None and num.country_code != 1 and phonenumbers.number_type(num) == T.FIXED_LINE_OR_MOBILE:
            out.append(region)
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Score openline against evals/dataset.csv.")
    ap.add_argument("--check", action="store_true", help="don't write the report; exit 1 if a score is under its floor")
    args = ap.parse_args(argv)
    rows = load()
    table = bundled_table()
    checker = Checker(None, table=table)
    results = [(r, checker.check(r["number"])) for r in rows]

    def pairs(pred):
        return [(r["expected"], res.type) for r, res in results if pred(r)]

    parts = ["nanp_official", "nanp_special", "published", "intl_plan", "intl_examples"]
    by_part = {p: score(pairs(lambda r, p=p: r["part"] == p)) for p in parts}
    independent = lambda r: r["part"] != "intl_examples"
    nanp = score(pairs(lambda r: r["group"] == "nanp" and independent(r)))
    world = score(pairs(lambda r: r["group"] == "world" and independent(r)))

    failures = []
    for (part, cls, metric), floor in FLOORS.items():
        got = by_part[part][0].get(cls, {}).get(metric)
        if got is None or got < floor:
            failures.append(f"{part} {cls} {metric} = {fmt(got)} (floor {floor})")
    if args.check:
        for f in failures:
            print("BELOW FLOOR:", f)
        print("eval floors:", "FAILED" if failures else "ok",
              f"(nanp_official agreement {fmt(by_part['nanp_official'][2])}, intl_plan agreement "
              f"{fmt(by_part['intl_plan'][2])}, {len(rows):,} rows)")
        return 1 if failures else 0

    info = table.info()
    misses = Counter()
    examples = defaultdict(list)
    for r, res in results:
        if r["expected"] != res.type and independent(r):
            key = (r["part"], r["expected"], res.type, res.reason.split(";")[0])
            misses[key] += 1
            who = r["basis"].split(":", 1)[-1].split("(")[0].strip()[:40]
            if len(examples[key]) < 3 and not any(who in e for e in examples[key]):     # one example per company
                examples[key].append(f"`{r['number']}` ({r['basis'][:70]})")
    n_part = Counter(r["part"] for r in rows)
    mixed = mixed_countries()
    L = []
    w = L.append
    w("# openline eval report")
    w("")
    w(f"Generated by `python evals/run_eval.py` with openline {openline.__version__}, libphonenumber "
      f"{phonenumbers.__version__}, block table built {info['built']} ({info['prefixes']:,} prefixes). "
      f"{len(rows):,} labelled numbers from public sources (`evals/dataset.csv`, built by `evals/build_dataset.py`).")
    w("")
    w("## What this measures, in one paragraph")
    w("")
    w("For the US and Canada it measures whether openline finds the right **original assignment**: given a number "
      "inside a prefix that the official NANPA or CNAC report assigns to a company we know to be a mobile carrier, "
      "an incumbent phone company or an internet-phone wholesaler, does openline give that type. For the rest of the "
      "world it measures whether openline's answer matches the country's published numbering plan. "
      "**It does not measure ported numbers**, and no free dataset can. See the last section before quoting any number here.")
    w("")
    paths, labelled, labelled_whole, empty = number_space(table)
    # Rows where the eval's label and the classifier both come from matching the company's name:
    # agreement there is close to automatic, so the headline also shows the score without them.
    core = [(r["expected"], res.type) for r, res in results
            if r["part"] == "nanp_official" and r["expected"] in ("mobile", "landline") and "METROPCS" not in r["basis"]]
    core_agree = sum(1 for e, g in core if e == g) / len(core)
    total_blocks = sum(paths.values())
    scored_share = sum(labelled_whole.values()) / total_blocks
    w("## Headline")
    w("")
    w("These are **agreement rates on original assignment**, not real-world accuracy. Read the next section before "
      "using either number.")
    w("")
    w("| part | numbers | agreement with the labels | what the labels are |")
    w("| --- | ---: | ---: | --- |")
    w(f"| US / Canada: mobile vs landline vs VoIP (`nanp_official`) | {n_part['nanp_official']:,} | "
      f"{fmt(by_part['nanp_official'][2])} | Official holder of the prefix + a hand-made list of what the large, unambiguous carriers are (32 groups in `company_labels.py`) |")
    w(f"| The same, leaving out every row whose label and classifier both rest on a company-name list "
      f"(VoIP, paging, MetroPCS) | {len(core):,} | {fmt(core_agree)} | Official holder + hand label, mobile and landline only |")
    w(f"| Rest of the world (`intl_plan`) | {n_part['intl_plan']:,} | {fmt(by_part['intl_plan'][2])} | "
      "National numbering plans for 21 countries, coded by hand |")
    w(f"| Published switchboards (`published`) | {n_part['published']:,} | {fmt(by_part['published'][2])} | "
      "Numbers printed on the institution's own page |")
    w("")
    w("## How much of the US/Canada number space the first row covers")
    w("")
    w(f"The table has {total_blocks:,} assigned thousands blocks. The eval can only score a block when its holder is one "
      f"of the hand-labelled companies **and** the prefix is not pooled (so the official report names the holder of every "
      f"number in it). That is **{scored_share:.1%}** of assigned blocks. Sampling is balanced by label (up to 3,000 per "
      "label per country), so the score is not weighted the way real lists are.")
    w("")
    w("| answer openline gives | share of assigned blocks | of which the eval can label | scored (labelled and not pooled) | how it is scored |")
    w("| --- | ---: | ---: | ---: | --- |")
    how = {
        "original_assignment_wireless_carrier": "against official holder + hand label",
        "original_assignment_incumbent_wireline": "against official holder + hand label",
        "original_assignment_voip_carrier": "circular: the eval's VoIP list and the classifier's were written by the same author",
        "original_assignment_competitive_wireline": "**not scored**: no independent label exists for these carriers",
        "original_assignment_wireless_carrier_by_name": "circular: mostly MetroPCS, matched by name on both sides",
        "paging_company_block": "circular: both the label and the classifier match paging-company names",
        "company_type_unknown": "not scored",
    }
    label = {
        "original_assignment_wireless_carrier": "`mobile` 0.85 (wireless carrier)",
        "original_assignment_incumbent_wireline": "`landline` 0.75 (incumbent)",
        "original_assignment_voip_carrier": "`voip` 0.7 (internet-phone wholesaler)",
        "original_assignment_competitive_wireline": "`landline` 0.6 (other competitive carrier)",
        "original_assignment_wireless_carrier_by_name": "`mobile` 0.75 (mobile carrier by name)",
        "paging_company_block": "`unknown` (paging company)",
        "company_type_unknown": "`unknown` (company of unknown kind)",
    }
    for reason, n in paths.most_common():
        w(f"| {label.get(reason, reason)} | {n / total_blocks:.1%} | {labelled[reason] / total_blocks:.1%} | "
          f"{labelled_whole[reason] / total_blocks:.1%} | {how.get(reason, '')} |")
    w("")
    w(f"On top of these, {empty:,} thousands blocks in pooled prefixes have no holder in the table. openline answers "
      "`unknown` for numbers in them (reason `block_not_assigned_unverified`). Nothing here scores that.")
    w("")
    w("So: the first headline row says the table and the official reports agree about who holds a prefix, and that "
      "the company kinds in the table match what the big carriers are known to be. It says nothing about the "
      f"{paths['original_assignment_competitive_wireline'] / total_blocks:.0%} of blocks held by other competitive "
      "carriers, where openline's `landline` answer is weakest, and nothing about ported numbers.")
    w("")
    w("## Per country group")
    w("")
    w("Precision, recall and F1 per class over every independent part of the dataset (everything except "
      "`intl_examples`). The US/Canada group includes easy rows (toll-free, 900, fictional 555 numbers) that lift "
      "its overall figure; read the per-class rows.")
    w("")
    w("| group | numbers | agreement | coverage (answer is not `unknown`) |")
    w("| --- | ---: | ---: | ---: |")
    for name, g in (("US / Canada / +1 (NANP)", nanp), ("Rest of the world", world)):
        n = sum(sum(v.values()) for v in g[3].values())
        w(f"| {name} | {n:,} | {fmt(g[2])} | {fmt(g[1])} |")
    w("")
    w("Coverage is counted over numbers whose expected type is not `unknown`.")
    w("")
    for title, s in (("US / Canada / +1 (NANP), all independent parts", nanp), ("Rest of the world, all independent parts", world)):
        w(f"### {title}")
        w("")
        w(table_md(s[0]))
        w("")
        w("Confusion matrix:")
        w("")
        w(confusion_md(s[3]))
        w("")
    w("## By part of the dataset")
    w("")
    about = {
        "nanp_official": "US/Canada numbers synthesised inside whole (non-pooled) prefixes. The holder comes from the official "
                         "NANPA and CNAC reports, and its type from the hand-made list in `evals/company_labels.py`. "
                         "Paging companies are labelled `unknown` because openline has no pager type.",
        "nanp_special": "+1 toll-free and 900 numbers, fictional 555-01XX numbers and impossible area codes.",
        "published": "Switchboard numbers printed on the institution's own contact page, each checked by fetching the page "
                     "(`evals/published_numbers.csv`). Small on purpose: only numbers that could be verified are in.",
        "intl_plan": "Numbers synthesised at random inside ranges that each country's numbering plan gives to one type. The "
                     "ranges were coded by hand from the author's knowledge of 21 national plans (the table at the top of "
                     "`evals/build_dataset.py`; each row names the regulator). They are not copied from libphonenumber, "
                     "but they are coarse: first digits only. Every miss here is a number openline called `invalid` "
                     "because libphonenumber's validity pattern for that country rejects the sub-range. That means the hand-coded ranges are "
                     "wider than what is really allocated; it is a weakness of these labels, and it also means this "
                     "part cannot show how openline does on sub-ranges it rejects.",
        "intl_examples": "libphonenumber's own example number for every region and type, where the example has one clear type. "
                         "**Circular**: openline uses libphonenumber for these, so this only proves the mapping and "
                         "plumbing are right across every country. Not included in the headline.",
    }
    for p in parts:
        stats, cov, acc, conf = by_part[p]
        w(f"### {p} ({n_part[p]:,} numbers)")
        w("")
        w(about[p])
        w("")
        wrong = sum(v for e in conf for g, v in conf[e].items() if g != e)
        as_invalid = sum(v for e in conf for g, v in conf[e].items() if g == "invalid" and e != "invalid")
        as_unknown = sum(v for e in conf for g, v in conf[e].items() if g == "unknown" and e != "unknown")
        w(f"Agreement {fmt(acc)}, coverage {fmt(cov)}. Of {wrong:,} misses, {wrong - as_invalid - as_unknown:,} gave a wrong type, "
          f"{as_invalid:,} were called `invalid` and {as_unknown:,} `unknown`.")
        w("")
        w(table_md(stats))
        w("")
        w(confusion_md(conf))
        w("")
    w("## Every kind of miss (independent parts)")
    w("")
    if misses:
        w("| part | expected | got | reason openline gave | count | examples |")
        w("| --- | --- | --- | --- | ---: | --- |")
        for key, n in misses.most_common(40):
            w(f"| {key[0]} | {key[1]} | {key[2]} | {key[3]} | {n:,} | {'; '.join(examples[key])} |")
    else:
        w("None.")
    w("")
    w("## Countries where openline answers `unknown`")
    w("")
    w(f"In {len(mixed)} countries or territories outside +1, libphonenumber's example mobile number comes back as "
      "\"fixed line or mobile\", so openline returns `unknown` for ordinary numbers there instead of guessing: "
      + ", ".join(mixed) + ". Other countries have some mixed ranges too (parts of India, for one); those numbers "
      "also come back `unknown`.")
    w("")
    w("## What this eval cannot measure")
    w("")
    w("1. **Ported numbers.** In the US and Canada a person can move a landline number to a mobile carrier, or a mobile "
      "number to an internet phone service. openline's free data shows only who the block was first assigned to. "
      "There is no free, public list of ported numbers to score against, so the size of this error is unknown. "
      "Real-world accuracy for US and Canadian numbers is probably lower than the scores above, by an amount this "
      "eval cannot estimate. "
      "Only a live lookup (exact mode, with the user's own Twilio key) sees ports.")
    w("1b. **Most of the US/Canada number space.** See the coverage table near the top: the score covers the share of "
      "blocks held by large labelled carriers in non-pooled prefixes. Blocks held by other competitive carriers, "
      "blocks in pooled prefixes, and empty blocks are not scored at all.")
    w("2. **Pooled prefixes.** The official NANPA report names one holder per prefix. In pooled prefixes the ten "
      "thousands blocks can belong to different companies, and the official block-level report is not available as a "
      "public download. So `nanp_official` only uses non-pooled prefixes. Block-level answers in pooled prefixes rest on "
      "localcallingguide.com's data and are not scored here. Non-pooled prefixes skew older and more rural.")
    w("3. **Companies we couldn't label.** Only prefixes held by companies in `evals/company_labels.py` are scored. "
      "Small and ambiguous carriers (cable companies, regional CLECs, companies that run both mobile and wireline under "
      "one name) are left out. openline is likely less accurate on them than on the big names scored here.")
    w("4. **Whether the VoIP label is right in practice.** `voip` here means \"the block belongs to a wholesaler that mostly "
      "serves internet phone services\". The eval's VoIP list and the classifier's VoIP list were written by the same author, "
      "so that score mostly shows the two lists agree. Some of those numbers are used by mobile brands. The same is true "
      "of the paging-company rows and the MetroPCS rows: label and classifier both match on the company's name.")
    w("5. **Whether a number is in service.** openline never calls or texts. A `valid` number can be disconnected.")
    w("6. **Label independence.** The company labels are hand-made from public knowledge of who the companies are, "
      "and do not read the type column of openline's table. But the author saw the data while writing both, "
      "so this is not a blind test.")
    w("7. **Confidence values.** The `confidence` field is a stated prior, not a calibrated probability. "
      "Nothing in this eval validates it.")
    w("8. **Real lists.** Every mobile and VoIP number here is synthetic, placed inside a public range or block, "
      "and written in clean international format. Real marketing lists have typos, old numbers, names and notes in "
      "the phone cell and odd formats. How openline reads messy cells is covered by unit tests "
      "(`tests/test_checker.py`), not scored here.")
    w("")
    w("## Changes made to the eval after its first run")
    w("")
    w("Recorded so the scores can be read fairly. After the first run the author (1) fixed four rows of the hand-coded "
      "numbering-plan table that were wrong (Japan 0800 is toll-free, not mobile; Japan 060 and Hong Kong 30 are not "
      "geographic; India 88 and 70 are not purely mobile); (2) limited `intl_examples` to examples with one clear type. "
      "One classifier fix also came out of the first run: two paging companies with BEEPER inside a longer word were being "
      "called mobile, and the pager name pattern was widened. No company label was removed to improve a score.")
    w("")
    w("## Notes on the misses")
    w("")
    w("- **landline expected, mobile given (Puerto Rico Telephone / Claro, MTS Inc.).** Each of these incumbents uses one "
      "company name for its wireline and its mobile network. The official report shows only the name; openline's table "
      "files these particular prefixes as wireless. The eval cannot tell which is right. They are counted as misses.")
    w("- **Yale's switchboard.** The whole 203-432 prefix is now held by Bandwidth (the official NANPA report agrees), "
      "so openline says `voip`. The desk phones are still a university switchboard. Both descriptions are true, "
      "and it shows how thin the line between `landline` and `voip` is.")
    w("- **`invalid` in `intl_plan`.** Random digits inside a hand-coded range sometimes land in a sub-range that "
      "libphonenumber's validity patterns reject, and openline reports them as `invalid`. Whether each of those sub-ranges "
      "is truly unallocated was not checked.")
    w("")
    if failures:
        w("## Below floor")
        w("")
        for f in failures:
            w(f"- {f}")
        w("")
    with open(os.path.join(HERE, "report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))
    print(f"wrote evals/report.md  (nanp_official agreement {fmt(by_part['nanp_official'][2])}, "
          f"intl_plan agreement {fmt(by_part['intl_plan'][2])}, scored share of US/Canada blocks {scored_share:.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
