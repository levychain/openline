"""The US / Canada / Caribbean (+1) block table: which company each prefix and thousands
block was assigned to, and what kind of company that is.

The table is the *original* assignment. It can't see numbers that were ported later.
"""

from __future__ import annotations

import datetime as dt
import gzip
import os
import re
import threading
from dataclasses import dataclass
from importlib import resources

USER_DATA = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
    "openline", "nanp_blocks.txt.gz",
)

# Competitive carriers whose numbers are mostly handed to internet phone services and apps
# (Google Voice, TextNow, Twilio, call centres, softphones). Matched on the company name in
# the block table. A block held by one of these is reported as `voip`.
# Curated by hand from the largest competitive holders in the table; see docs/edge-cases.md.
# Cable-company home phone (Comcast IP Phone, Charter, TWC) is deliberately NOT here: it is a
# fixed line in a house, so it is reported as `landline`.
VOIP_NAME = re.compile(
    r"\b(BANDWIDTH\.COM|ONVOY|INTELIQUENT|NEUTRAL TANDEM|PEERLESS NETWORK|TWILIO|TELNYX|VONAGE|"
    r"YMAX|MAGICJACK|IP HORIZON|COMMIO|THINQ|TELI COMMUNICATIONS|BRIGHTLINK|VOXBONE|PLIVO|"
    r"SINCH|GOOGLE|RINGCENTRAL|8X8|OOMA|DIALPAD|NUMBERBARN|TERRA NOVA TELECOM|HD CARRIER|"
    r"TEXTNOW|PINGER|SKYPE|FRACTEL|NUSO|SIGNALWIRE|FLOWROUTE|TON80|CSC VOICE|IRISTEL|FIBERNETICS|"
    r"ISP TELECOM|DISTRIBUTEL|SKYETEL|OPENTACT|WIDE VOICE|PEERING HUB|AIRUS|INTELEPEER|EXIANT|VOIP|VOICE OVER IP)\b"
)

# Mobile carriers that hold some blocks under a competitive-carrier company code.
WIRELESS_NAME = re.compile(
    r"\b(METROPCS|T-MOBILE|CELLCO|VERIZON WIRELESS|CINGULAR|SPRINT SPECTRUM|CRICKET|"
    r"UNITED STATES CELLULAR|US CELLULAR|WIRELESS|CELLULAR|PCS|MOBILITY|MOBILE)\b"
)


# Paging companies are filed as wireless carriers, but a pager is not a mobile phone.
PAGER_NAME = re.compile(r"\bSPOK\b|PAGING|PAGER|BEEPER|\bMESSAGING\b|ARCH WIRELESS|METROCALL|USA MOBILITY")


MIN_FULL_TABLE_BYTES = 500_000    # a full table is about 1.8 MB; anything far smaller is partial or broken


def peek_built(fh) -> str:
    """Read just the build date from the top of a table file."""
    with gzip.GzipFile(fileobj=fh) as gz:
        head = gz.read(400).decode("utf-8", "replace")
    m = re.search(r"^#built\t(\S+)", head, re.M)
    return m.group(1) if m else ""


@dataclass(frozen=True)
class Block:
    """What the table says about one number's block."""
    status: str            # "assigned", "block_not_assigned", "prefix_not_assigned" or "no_data"
    ocn: str = ""
    company: str = ""
    company_type: str = ""  # I (incumbent wireline), C (competitive carrier), W (wireless), ? (unknown)
    pooled: bool = False
    official: bool = False  # the area code is covered by the official NANPA / CNAC prefix reports


class BlockTable:
    def __init__(self, path: str | None = None):
        self.path = path
        self.meta: dict[str, str] = {}
        self.regions: dict[str, str] = {}
        self.ocns: dict[str, tuple[str, str]] = {}
        self.prefixes: dict[str, str] = {}
        self.official_npas: set[str] = set()
        self._skip_user = False
        self._loaded = False
        self._lock = threading.Lock()

    def _open(self):
        if self.path:
            return open(self.path, "rb")
        bundled = resources.files("openline.data").joinpath("nanp_blocks.txt.gz")
        if os.path.exists(USER_DATA) and not self._skip_user:   # a copy from `update-data`: used when it is newer
            try:
                with bundled.open("rb") as fh:
                    shipped = peek_built(fh)
                with open(USER_DATA, "rb") as fh:
                    mine = peek_built(fh)
            except (OSError, EOFError, ValueError):
                shipped, mine = "", ""
            if mine and mine >= shipped and os.path.getsize(USER_DATA) > MIN_FULL_TABLE_BYTES:
                self.path = USER_DATA
                return open(USER_DATA, "rb")
        self.path = "bundled"
        return bundled.open("rb")

    def _read(self) -> None:
        self.meta, self.regions, self.ocns, self.prefixes = {}, {}, {}, {}
        with self._open() as raw:
            text = gzip.decompress(raw.read()).decode("utf-8")
        for line in text.splitlines():
            if not line:
                continue
            if line[0] == "#":
                key, _, value = line[1:].partition("\t")
                self.meta[key] = value
                continue
            p = line.split("\t")
            kind = p[0]
            if kind == "P" and len(p) >= 4 and "," not in p[3]:
                self.prefixes[p[1] + p[2]] = p[3]
            elif kind == "B" and len(p) >= 4 and p[3].count(",") == 9:      # a pooled row has exactly ten blocks
                self.prefixes[p[1] + p[2]] = p[3]
            elif kind == "O" and len(p) >= 4:
                self.ocns[p[1]] = (p[2], p[3])
            elif kind == "R" and len(p) >= 3:
                self.regions[p[1]] = p[2]
        self.official_npas = set(self.meta.get("official_npas", "").split(","))

    def load(self) -> "BlockTable":
        if self._loaded:
            return self
        with self._lock:
            if self._loaded:
                return self
            try:
                self._read()
                usable = self.path != USER_DATA or self._sane_user_copy()
            except (OSError, EOFError, ValueError):
                if self.path != USER_DATA:
                    raise
                usable = False
            if not usable:
                # A downloaded table that is broken, partial or dated in the future must not replace the real one.
                self._skip_user, self.path = True, None
                self._read()
            self._loaded = True
        return self

    def _sane_user_copy(self) -> bool:
        try:
            future = dt.date.fromisoformat(self.meta.get("built", "")) > dt.date.today() + dt.timedelta(days=1)
        except ValueError:
            return False
        return len(self.prefixes) >= 100_000 and not future

    @property
    def built(self) -> str:
        return self.load().meta.get("built", "")

    def age_days(self, today: dt.date | None = None) -> int | None:
        try:
            built = dt.date.fromisoformat(self.built)
        except ValueError:
            return None
        return ((today or dt.date.today()) - built).days

    def lookup(self, national: str) -> Block:
        """`national` is the 10-digit number (area code + prefix + line)."""
        self.load()
        npa, key, x = national[:3], national[:6], national[6:7]
        if npa not in self.regions:
            return Block("no_data")
        entry = self.prefixes.get(key)
        if entry is None:
            return Block("prefix_not_assigned", official=npa in self.official_npas)
        pooled = "," in entry
        ocn = entry.split(",")[int(x)] if pooled else entry
        if not ocn:
            return Block("block_not_assigned", pooled=True)
        ctype, name = self.ocns.get(ocn, ("?", ""))
        return Block("assigned", ocn, name, ctype, pooled)

    def info(self) -> dict:
        self.load()
        return {
            "path": self.path,
            "built": self.built,
            "age_days": self.age_days(),
            "prefixes": len(self.prefixes),
            "companies": len(self.ocns),
            "area_codes": len(self.regions),
            "source": self.meta.get("source", ""),
            "nanpa_check": self.meta.get("nanpa_check", ""),
            "cnac_check": self.meta.get("cnac_check", ""),
        }


def validate_file(path: str, min_prefixes: int = 100_000) -> BlockTable:
    """Load a candidate data file and refuse it if it looks wrong. Used by update-data."""
    table = BlockTable(path).load()
    if table.meta.get("format") != "1":
        raise ValueError("not an openline block table (format header missing)")
    if len(table.prefixes) < min_prefixes:
        raise ValueError(f"only {len(table.prefixes):,} prefixes; a full table has well over {min_prefixes:,}")
    if not table.ocns or not table.regions:
        raise ValueError("company or area-code table is empty")
    return table


_default: BlockTable | None = None


def default_table() -> BlockTable:
    global _default
    if _default is None:
        _default = BlockTable()
    return _default


def reset_default() -> None:
    global _default
    _default = None
