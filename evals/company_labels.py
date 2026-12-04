"""Hand-labelled companies for the eval's ground truth.

These labels are the eval's own knowledge of what each company is. They do not read the
company-type column of openline's block table, and they are not shared with the classifier
(src/openline/nanp.py keeps its own lists). First match wins.

Only companies whose business is unambiguous are labelled. Everything else is left out of
the eval, and evals/report.md says how much that is.
"""

import re

LABELS = [
    # ---- pagers: openline has no pager type, so the right answer is `unknown`
    ("unknown", "paging company", r"\bSPOK\b|AMERICAN MESSAGING|PAGING|BEEPER"),

    # ---- mobile network operators (US)
    ("mobile", "Verizon Wireless", r"CELLCO PARTNERSHIP|VERIZON WIRELESS"),
    ("mobile", "AT&T Mobility", r"NEW CINGULAR WIRELESS"),
    ("mobile", "T-Mobile and the networks it absorbed",
     r"T-MOBILE|OMNIPOINT|POWERTEL|SUNCOM|AERIAL COMMUNICATIONS|METROPCS|SPRINT SPECTRUM|VOICESTREAM"),
    ("mobile", "UScellular", r"UNITED STATES CELLULAR|USCC"),
    ("mobile", "C Spire", r"CELLULAR SOUTH"),
    ("mobile", "Liberty Mobile Puerto Rico", r"LIBERTY MOBILE"),
    ("mobile", "Cricket", r"CRICKET COMM"),
    # ---- mobile network operators (Canada)
    ("mobile", "Bell Mobility", r"^Bell Mobility"),
    ("mobile", "Rogers Wireless", r"^Rogers Communications Canada Inc\. \(Wireless\)"),
    ("mobile", "TELUS Mobility", r"^TELUS Mobility"),
    ("mobile", "Fido", r"^Fido Solutions"),
    ("mobile", "SaskTel Mobility", r"^SaskTel Mobility"),
    ("mobile", "Freedom Mobile", r"^Freedom Mobile"),

    # ---- wholesale internet-phone carriers
    ("voip", "Onvoy / Inteliquent (Sinch)", r"\bONVOY\b|INTELIQUENT"),
    ("voip", "Bandwidth", r"BANDWIDTH\.COM"),
    ("voip", "Telnyx", r"\bTELNYX\b"),
    ("voip", "Vonage", r"\bVONAGE\b"),
    ("voip", "Peerless Network", r"PEERLESS NETWORK"),
    ("voip", "Twilio", r"\bTWILIO\b"),

    # ---- incumbent local phone companies (US)
    ("landline", "AT&T incumbent companies",
     r"PACIFIC BELL|SOUTHWESTERN BELL|BELLSOUTH TELECOMM|ILLINOIS BELL|MICHIGAN BELL|OHIO BELL|WISCONSIN BELL|"
     r"INDIANA BELL|NEVADA BELL"),
    ("landline", "Verizon incumbent companies",
     r"^VERIZON (NEW YORK|NEW JERSEY|PENNSYLVANIA|NEW ENGLAND|MARYLAND|VIRGINIA|WASHINGTON DC|DELAWARE|SOUTH)\b"),
    ("landline", "Lumen / CenturyLink / Brightspeed incumbent companies",
     r"^QWEST CORPORATION|^CENTURYLINK OF|^CENTURYTEL OF|^BRIGHTSPEED OF|CENTRAL TEL\. CO\.|^EMBARQ"),
    ("landline", "Frontier incumbent companies",
     r"^FRONTIER (CALIFORNIA|FLORIDA|SOUTHWEST|NORTH|WEST VIRGINIA|TELEPHONE|COMMUNICATIONS OF)|SOUTHERN NEW ENGLAND TELCO|"
     r"^CITIZENS TEL"),
    ("landline", "Windstream incumbent companies", r"^WINDSTREAM (?!.*(NUVOX|KDL|COMMUNICATIONS, LLC))|^VALOR TELECOMM"),
    ("landline", "Other incumbents",
     r"^HAWAIIAN TELCOM|^CINCINNATI BELL$|^PUERTO RICO TEL|^ZIPLY FIBER NORTHWEST|^CONSOLIDATED COMM OF"),
    # Not labelled on purpose: Videotron, Rogers without a (Wireless)/(Cable) suffix, cable companies,
    # regional competitive carriers.
    # ---- incumbent local phone companies (Canada)
    ("landline", "Bell Canada", r"^Bell Canada$"),
    ("landline", "TELUS wireline", r"^TELUS$|^TELUS Quebec$"),
    ("landline", "Bell Aliant", r"^Aliant Telecom"),
    ("landline", "SaskTel wireline", r"^SaskTel$"),
    ("landline", "Bell MTS", r"^MTS Inc\.$"),
    ("landline", "Telebec / Northwestel", r"^Telebec|^Northwestel"),
]

_COMPILED = [(label, basis, re.compile(pattern, re.I)) for label, basis, pattern in LABELS]


def label_for(company: str):
    """Return (label, basis) for a company name from an official report, or None."""
    for label, basis, rx in _COMPILED:
        if rx.search(company):
            return label, basis
    return None
