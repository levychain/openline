#!/usr/bin/env python3
"""Build evals/dataset.csv: labelled phone numbers from public sources only.

No private numbers. Mobile and VoIP numbers are synthesised inside ranges or blocks whose
type is public knowledge; nobody's real number is looked up. Run it again to refresh:

    python evals/build_dataset.py            # needs the network once (official NANPA / CNAC files)

Parts (the `part` column):
  nanp_official   US/Canada numbers inside whole prefixes (not pooled) whose holder is named in the
                  official NANPA / CNAC code reports, labelled with evals/company_labels.py
  nanp_special    +1 toll-free and premium area codes (FCC / NANPA), and fictional 555-01XX numbers
  published       switchboard numbers printed on the institution's own page (evals/published_numbers.csv)
  intl_plan       numbers synthesised from national numbering plans, hand-coded below from the author's
                  knowledge of each plan. Each row names the regulator; the prefixes are coarse (first digits
                  only), so some random numbers fall in sub-ranges nobody holds.
  intl_examples   libphonenumber's own example number for every region and type. Circular on purpose:
                  it checks openline's mapping and plumbing, not libphonenumber. Reported separately.
"""

from __future__ import annotations

import csv
import io
import os
import random
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import phonenumbers  # noqa: E402
from phonenumbers import PhoneNumberType as T  # noqa: E402

from company_labels import label_for  # noqa: E402
from openline.build_data import CNAC_URL, DEFAULT_CACHE, NANPA_URL, cached  # noqa: E402

SEED = 20261204
PER_LABEL_CAP = 3000          # per label, per country, in nanp_official
UNKNOWN_CAP = 300             # paging companies: few, so they don't pad the headline
ITU = "https://www.itu.int/oth/T0202.aspx?parent=T0202"   # ITU-T index of national numbering plans
REGULATOR = {
    "GB": "https://www.ofcom.org.uk", "DE": "https://www.bundesnetzagentur.de", "FR": "https://www.arcep.fr",
    "ES": "https://www.cnmc.es", "IT": "https://www.agcom.it", "NL": "https://www.acm.nl", "AU": "https://www.acma.gov.au",
    "NZ": "https://www.nad.org.nz", "IL": "https://www.gov.il/en/departments/ministry_of_communications",
    "JP": "https://www.soumu.go.jp", "IN": "https://dot.gov.in", "BR": "https://www.gov.br/anatel",
    "ZA": "https://www.icasa.org.za", "CH": "https://www.bakom.admin.ch", "SG": "https://www.imda.gov.sg",
    "HK": "https://www.ofca.gov.hk", "KR": "https://www.msit.go.kr", "CN": "https://www.miit.gov.cn",
    "SE": "https://www.pts.se", "IE": "https://www.comreg.ie", "PL": "https://www.uke.gov.pl",
}

# (region, cc, label, national-number prefixes, total national-number length, authority)
PLANS = [
    ("GB", "44", "mobile", ["74", "75", "77", "78", "79"], 10, "Ofcom National Telephone Numbering Plan: 07 mobile"),
    ("GB", "44", "landline", ["20", "121", "131", "141", "161", "113", "117"], 10, "Ofcom: 01/02 geographic"),
    ("GB", "44", "toll_free", ["800", "808"], 10, "Ofcom: 080 freephone"),
    ("GB", "44", "voip", ["56"], 10, "Ofcom: 056 location-independent electronic communications"),
    ("DE", "49", "mobile", ["151", "152", "157", "159", "160", "162", "170", "171", "172", "173", "174", "175"], None,
     "Bundesnetzagentur: (0)15/(0)16/(0)17 Mobile Dienste"),
    ("DE", "49", "landline", ["30", "40", "69", "89", "221"], 9, "Bundesnetzagentur: Ortsnetzrufnummern"),
    ("FR", "33", "mobile", ["6", "73", "74", "75", "76", "77", "78"], 9, "ARCEP: 06/07 mobiles"),
    ("FR", "33", "landline", ["1", "2", "3", "4", "5"], 9, "ARCEP: 01-05 géographiques"),
    ("FR", "33", "voip", ["9"], 9, "ARCEP: 09 non-géographiques"),
    ("ES", "34", "mobile", ["6", "71", "72", "73", "74"], 9, "CNMC: 6 y 7 móviles"),
    ("ES", "34", "landline", ["91", "93", "95", "96"], 9, "CNMC: 8 y 9 geográficos"),
    ("ES", "34", "toll_free", ["900"], 9, "CNMC: 900 cobro revertido"),
    ("IT", "39", "mobile", ["32", "33", "34", "36", "38", "39"], 10, "AGCOM: decade 3 mobile"),
    ("IT", "39", "landline", ["02", "06", "011", "081"], 10, "AGCOM: decade 0 geographic"),
    ("NL", "31", "mobile", ["61", "62", "63", "64", "65", "68"], 9, "ACM Nummerplan: 06 mobiel"),
    ("NL", "31", "landline", ["20", "10", "30", "70"], 9, "ACM Nummerplan: geografisch"),
    ("AU", "61", "mobile", ["4"], 9, "ACMA Numbering Plan: 04 mobile"),
    ("AU", "61", "landline", ["2", "3", "7", "8"], 9, "ACMA Numbering Plan: 02/03/07/08 geographic"),
    ("AU", "61", "toll_free", ["1800"], 10, "ACMA Numbering Plan: 1800 freephone"),
    ("NZ", "64", "mobile", ["21", "22", "27"], None, "NZ Number Administration Deed: 02 mobile"),
    ("IL", "972", "mobile", ["50", "52", "53", "54", "58"], 9, "Israel Ministry of Communications numbering plan: 05X mobile"),
    ("IL", "972", "landline", ["2", "3", "4", "8", "9"], 8, "Israel Ministry of Communications: 02/03/04/08/09 geographic"),
    ("JP", "81", "mobile", ["70", "90", "801", "802", "803", "805", "807", "808", "809"], 10, "MIC Japan: 070/080/090 mobile"),
    ("JP", "81", "landline", ["33", "35", "66"], 9, "MIC Japan: 03 Tokyo, 06 Osaka"),
    ("JP", "81", "voip", ["50"], 10, "MIC Japan: 050 IP telephony"),
    ("IN", "91", "mobile", ["98", "99", "97", "96", "94", "93", "90"], 10, "DoT India National Numbering Plan: 9x mobile series"),
    ("BR", "55", "mobile", ["119", "219", "319"], 11, "Anatel: celular 9 + 8 dígitos"),
    ("BR", "55", "landline", ["113", "213", "313"], 10, "Anatel: fixo 2-5 + 7 dígitos"),
    ("ZA", "27", "mobile", ["72", "73", "74", "76", "82", "83", "84"], 9, "ICASA Numbering Plan: 06-08 mobile"),
    ("ZA", "27", "landline", ["11", "21", "31"], 9, "ICASA Numbering Plan: geographic"),
    ("CH", "41", "mobile", ["76", "77", "78", "79"], 9, "BAKOM/OFCOM numbering plan: 07x mobile"),
    ("CH", "41", "landline", ["44", "31", "22"], 9, "BAKOM/OFCOM: geographic"),
    ("SG", "65", "mobile", ["8", "9"], 8, "IMDA National Numbering Plan: 8/9 mobile"),
    ("SG", "65", "landline", ["6"], 8, "IMDA: 6 PSTN"),
    ("SG", "65", "voip", ["3"], 8, "IMDA: 3 IP telephony"),
    ("HK", "852", "landline", ["2"], 8, "OFCA Numbering Plan: 2 fixed"),
    ("HK", "852", "mobile", ["6", "9"], 8, "OFCA Numbering Plan: 5/6/9 mobile"),
    ("KR", "82", "mobile", ["10"], 10, "MSIT Korea: 010 mobile"),
    ("KR", "82", "landline", ["2"], 9, "MSIT Korea: 02 Seoul"),
    ("KR", "82", "voip", ["70"], 10, "MSIT Korea: 070 internet telephony"),
    ("CN", "86", "mobile", ["138", "139", "150", "186", "188"], 11, "MIIT: 13x/15x/18x mobile"),
    ("CN", "86", "landline", ["10", "21"], 10, "MIIT: 010 Beijing, 021 Shanghai"),
    ("SE", "46", "mobile", ["70", "72", "73", "76"], 9, "PTS nummerplan: 07 mobil"),
    ("SE", "46", "landline", ["8"], 8, "PTS nummerplan: 08 Stockholm"),
    ("IE", "353", "mobile", ["83", "85", "86", "87", "89"], 9, "ComReg Numbering Conditions: 08x mobile"),
    ("IE", "353", "landline", ["1"], 8, "ComReg: 01 Dublin"),
    ("PL", "48", "mobile", ["50", "51", "60", "66", "69", "78", "79", "88"], 9, "UKE: sieci ruchome"),
    ("PL", "48", "landline", ["22", "12", "61"], 9, "UKE: strefy numeracyjne"),
]
PER_PLAN = 40


def nanp_official(rng, cache):
    out = []
    raw = cached(NANPA_URL, os.path.join(cache, "nanpa_utilized.zip"), 0, print)
    z = zipfile.ZipFile(io.BytesIO(raw))
    lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    stamp = lines[0].split("File Updated")[-1].strip()
    pool: dict[str, list] = {}
    for line in lines[1:]:
        p = [c.strip() for c in line.split("\t")]
        # assigned, in service, and NOT pooled: the whole prefix belongs to the named holder
        if len(p) < 11 or p[6] != "AS" or p[9] != "N" or p[10] != "Yes":
            continue
        company = p[3].strip('"').strip()
        found = label_for(company)
        if found:
            pool.setdefault(found[0], []).append((p[1].replace("-", ""), company, found[1]))
    for label, items in sorted(pool.items()):
        rng.shuffle(items)
        for prefix, company, basis in items[:UNKNOWN_CAP if label == "unknown" else PER_LABEL_CAP]:
            out.append(("+1" + prefix + f"{rng.randrange(10000):04d}", label, "nanp", "nanp_official",
                        f"NANPA code holder: {company} ({basis})", f"{NANPA_URL} (file updated {stamp})"))
    raw = cached(CNAC_URL, os.path.join(cache, "cnac.zip"), 0, print)
    z = zipfile.ZipFile(io.BytesIO(raw))
    pool = {}
    stamp = "?"
    for row in csv.reader(io.StringIO(z.read(z.namelist()[0]).decode("latin-1"))):
        if len(row) >= 10 and not row[0] and row[9]:
            stamp = row[9]
        if len(row) < 8 or not row[0].isdigit() or row[2] != "In Service" or row[3] != "N":
            continue
        found = label_for(row[6])
        if found:
            pool.setdefault(found[0], []).append((row[0] + row[1], row[6], found[1]))
    for label, items in sorted(pool.items()):
        rng.shuffle(items)
        for prefix, company, basis in items[:UNKNOWN_CAP if label == "unknown" else PER_LABEL_CAP]:
            out.append(("+1" + prefix + f"{rng.randrange(10000):04d}", label, "nanp", "nanp_official",
                        f"CNAC code holder: {company} ({basis})", f"{CNAC_URL} (file dated {stamp})"))
    return out


def nanp_special(rng):
    out = []
    fcc = "https://www.fcc.gov/consumers/guides/what-toll-free-number-and-how-does-it-work"
    for npa in ("800", "888", "877", "866", "855", "844", "833"):
        for _ in range(30):
            out.append((f"+1{npa}{rng.randrange(2, 10)}{rng.randrange(10**6):06d}", "toll_free", "nanp", "nanp_special",
                        f"FCC: {npa} is a toll-free code", fcc))
    for _ in range(60):
        out.append((f"+1900{rng.randrange(2, 10)}{rng.randrange(10**6):06d}", "premium", "nanp", "nanp_special",
                    "NANPA: 900 is premium rate", "https://www.nanpa.com/numbering/9yy-nxx-codes"))
    areas = ["212", "213", "312", "415", "617", "202", "305", "404", "214", "206", "303", "702", "602", "713", "907",
             "808", "416", "514", "604", "403"]
    for npa in areas:
        for _ in range(10):
            out.append((f"+1{npa}55501{rng.randrange(100):02d}", "invalid", "nanp", "nanp_special",
                        "555-0100 to 555-0199 are reserved for fiction; no carrier holds them",
                        "https://www.nanpa.com/numbering/555-line-numbers"))
    for npa in ("200", "211", "311", "411", "911", "000", "123"):       # not area codes
        out.append((f"+1{npa}5550123", "invalid", "nanp", "nanp_special", f"{npa} is not an assignable area code",
                    "https://secure.nanpa.com/public-report/npa/search-area-codes"))
    return out


def published():
    out = []
    with open(os.path.join(HERE, "published_numbers.csv"), encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            group = "nanp" if row["number"].startswith("+1") else "world"
            out.append((row["number"], row["expected"], group, "published",
                        f"{row['name']}: printed on its own page, checked {row['verified_on']}", row["source_url"]))
    return out


def intl_plan(rng):
    out = []
    for region, cc, label, prefixes, length, authority in PLANS:
        made = tries = 0
        while made < PER_PLAN and tries < PER_PLAN * 30:
            tries += 1
            prefix = rng.choice(prefixes)
            if length is None:      # variable length: take the length of libphonenumber's example for that type
                t = {"mobile": T.MOBILE, "landline": T.FIXED_LINE}[label]
                n = len(str(phonenumbers.example_number_for_type(region, t).national_number))
            else:
                n = length
            body = prefix + "".join(str(rng.randrange(10)) for _ in range(n - len(prefix)))
            out.append((f"+{cc}{body}", label, "world", "intl_plan", f"{region} numbering plan: {authority}",
                        f"{REGULATOR[region]} (regulator); {ITU} (plan index)"))
            made += 1
    return out


def intl_examples():
    names = {T.MOBILE: "mobile", T.FIXED_LINE: "landline", T.VOIP: "voip", T.TOLL_FREE: "toll_free",
             T.PREMIUM_RATE: "premium"}
    out = []
    for region in sorted(phonenumbers.SUPPORTED_REGIONS):
        for t, label in names.items():
            num = phonenumbers.example_number_for_type(region, t)
            if num is None:
                continue
            actual = phonenumbers.number_type(num)
            if actual != t:        # "fixed line or mobile" examples are listed in the report instead
                continue
            e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
            group = "nanp" if num.country_code == 1 else "world"
            out.append((e164, label, group, "intl_examples", f"libphonenumber {phonenumbers.__version__} example for {region}",
                        "https://github.com/google/libphonenumber"))
    return out


def main() -> int:
    rng = random.Random(SEED)
    rows = nanp_official(rng, DEFAULT_CACHE if len(sys.argv) < 2 else sys.argv[1])
    rows += nanp_special(rng) + published() + intl_plan(rng) + intl_examples()
    seen, unique = set(), []
    for r in rows:
        if (r[0], r[3]) not in seen:
            seen.add((r[0], r[3]))
            unique.append(r)
    path = os.path.join(HERE, "dataset.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["number", "expected", "group", "part", "basis", "source"])
        w.writerows(unique)
    print(f"wrote {len(unique):,} rows -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
