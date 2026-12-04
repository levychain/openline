"""Decide what kind of line a phone number is: mobile, landline, voip, toll_free, premium,
unknown or invalid. Runs offline. Nothing here sends a number anywhere.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation

import phonenumbers
from phonenumbers import PhoneNumberType as T
from phonenumbers import carrier as _carrier

from .nanp import PAGER_NAME, VOIP_NAME, WIRELESS_NAME, BlockTable, default_table

TYPES = ("mobile", "landline", "voip", "toll_free", "premium", "unknown", "invalid")

# Confidence values are stated priors, not measurements. See docs/how-it-works.md.
CONF_RANGE = 0.95            # libphonenumber: the country gives this range one type
CONF_SPECIAL = 0.99          # toll-free / premium ranges
CONF_NANP_WIRELESS = 0.85    # block assigned to a wireless carrier
CONF_NANP_WIRELESS_BY_NAME = 0.75  # filed as a competitive carrier, but the name is a mobile carrier's
CONF_NANP_INCUMBENT = 0.75   # block assigned to the incumbent phone company
CONF_NANP_COMPETITIVE = 0.6  # block assigned to a competitive carrier (cable, business lines)
CONF_NANP_VOIP = 0.7         # block assigned to a carrier that mostly serves internet phone services
CONF_NANP_RANGE = 0.8        # +1 Caribbean / Pacific ranges from libphonenumber: same porting blind spot as the US
CONF_NOT_ASSIGNED = 0.85     # no carrier holds the prefix, per the official reports, and the table is fresh
CONF_GUESSED_PLUS = 0.7      # ceiling when we had to assume a missing "+"
FRESH_DAYS = 60              # how long we trust "nobody holds this prefix"
_INTERPRETATION_NOTES = {"words_removed", "letters_read_as_digits", "first_of_several_numbers_in_cell",
                         "assumed_missing_plus", "read_00_as_dialling_prefix", "read_011_as_dialling_prefix"}
_GUESS_NOTES = {"assumed_missing_plus", "read_00_as_dialling_prefix", "read_011_as_dialling_prefix"}
MAX_LOOKUP_FAILURES = 3      # exact mode: stop calling the paid lookup after this many failures in a row

_RANGE_TYPES = {
    T.MOBILE: ("mobile", CONF_RANGE, "mobile_range"),
    T.FIXED_LINE: ("landline", CONF_RANGE, "landline_range"),
    T.VOIP: ("voip", CONF_RANGE, "voip_range"),
    T.TOLL_FREE: ("toll_free", CONF_SPECIAL, "toll_free_range"),
    T.PREMIUM_RATE: ("premium", CONF_SPECIAL, "premium_range"),
    T.SHARED_COST: ("premium", CONF_RANGE, "shared_cost_range"),
    T.PERSONAL_NUMBER: ("unknown", 0.0, "personal_number_range"),
    T.PAGER: ("unknown", 0.0, "pager_range"),
    T.UAN: ("unknown", 0.0, "company_number_range"),
    T.VOICEMAIL: ("unknown", 0.0, "voicemail_range"),
}

_SCI = re.compile(r"^\s*[+-]?\d+(?:[.,]\d+)?[eE]\+?\d+\s*$")
_FLOAT_TAIL = re.compile(r"^(\+?\d{7,})\.0$")      # 12125550123.0, not a price like 800734071.00
_CURRENCY = re.compile(r"[$\u00a3\u20ac\u00a5\u20b9\u20aa]")
# 20245611.00, 2024561111,00, 848.644.409,32, 1,234,567.89. Not 01.42.68.53.00 (a French phone number).
_DECIMAL_AMOUNT = re.compile(r"^[+-]?(?:\d[\d ]*[.,]\d{1,2}|\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,3}(?:,\d{3})+\.\d{1,2})$")
_EXT_MARK = re.compile(r"(?i)(?<![^\W\d_])(?:extension|ext|x)(?![^\W\d_])|#|;ext=")     # any sign that an extension was meant
_HAS_DIGIT = re.compile(r"\d")
# Words people put next to a number: dropped at the edges of a cell without a flag.
_LABEL_WORDS = {"fax", "home", "work", "office", "cell", "cellular", "cellphone", "mobile", "mob", "phone", "ph", "tel",
                "telephone", "direct", "main", "whatsapp", "sms", "text", "voice", "landline", "primary", "secondary",
                "other", "number", "no", "call", "p", "m", "c", "h", "w", "o", "t", "f"}
_LABEL_PREFIX = re.compile(r"(?i)^\s*(?:%s)\s*[.:#]+\s*(?=[+(\d])" % "|".join(sorted(_LABEL_WORDS, key=len, reverse=True)))
_EXT_WORD = re.compile(r"(?i)(?<![a-z])(?:extension|ext|x)(?=[\s.=:]*\d)")     # ext 5, x22, ext.345
_EXT_TOKENS = {"ext", "ext.", "x", "extension"}
_EXT_ONLY = re.compile(r"(?i)^\s*(?:extension|ext|x)[\s.:=#]*\d")
_LETTER = re.compile(r"[^\W\d_]")            # a letter in any alphabet
_PHONE_CONTEXT = re.compile(r"(?i);(?!ext=)[a-z-]+=[^;]*")                      # tel:...;phone-context=x
_EDGE_PUNCT = ".,:;()[]{}\"'!?-\u2013\u2014"


@dataclass
class LineResult:
    input: str
    valid: bool
    e164: str | None
    country: str | None
    type: str
    carrier: str | None
    source: str
    confidence: float
    reason: str
    extension: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _invalid(raw: str, reason: str) -> LineResult:
    return LineResult(raw, False, None, None, "invalid", None, "libphonenumber", 1.0, reason)


def clean_cell(raw) -> tuple[str, str | None]:
    """Undo what spreadsheets do to phone numbers. Returns (text, problem)."""
    if raw is None:
        return "", "empty"
    text = str(raw).strip().strip("'\"").strip()
    if text.startswith("="):                      # ="+12125550123" style export
        text = text[1:].strip().strip("'\"").strip()
    if not text:
        return "", "empty"
    if _CURRENCY.search(text):
        return text, "looks_like_a_price"
    if _SCI.match(text):
        if text.lstrip().startswith("-"):           # a negative quantity is not a phone number
            return text, "not_a_number"
        try:
            value = Decimal(text.replace(",", "."))
        except InvalidOperation:
            return text, "not_a_number"
        mantissa = text.lower().split("e")[0].lstrip("+-").replace(".", "").replace(",", "")
        if value.adjusted() > 18:                 # 1E+30: no phone number is that long, and Decimal would overflow
            return text, "excel_scientific_notation_lost_digits"
        digits = format(value.quantize(Decimal(1)), "f").lstrip("-")
        # 1.21E+10 keeps 3 of 11 digits: the rest are gone, and guessing zeros would be a lie.
        if len(mantissa.rstrip("0")) < len(digits.rstrip("0")) or len(mantissa) < len(digits):
            return text, "excel_scientific_notation_lost_digits"
        return digits, None
    m = _FLOAT_TAIL.match(text)                   # 12125550123.0 (a number column read as float)
    if m:
        text = m.group(1)
    elif _DECIMAL_AMOUNT.match(text):
        return text, "looks_like_a_price"
    return text, None


# What separates two numbers in one cell. A slash only counts with a space on each side: in Germany
# and Austria `0221/9876543` is ONE number (area code / subscriber), and cutting it there would
# return a number that isn't in the cell.
_SPLIT = re.compile(r"\s*(?:[,;|&\n\r\t]|\s/\s|\bor\b|\band\b)\s*", re.I)


def first_number(text: str) -> tuple[str, bool]:
    """`202 456 1111, 202 456 1112` -> the first number, and True. One number per cell is the norm.

    The piece returned always starts where the cell's digits start, so it can only ever be the
    first thing written there. If the first piece with digits isn't a full number, nothing is split.
    """
    parts = [p for p in _SPLIT.split(text) if p]
    with_digits = [p for p in parts if any(c.isdigit() for c in p)]
    full = [p for p in with_digits if sum(c.isdigit() for c in p) >= 7]
    if len(full) >= 2 and with_digits[0] is full[0]:
        return full[0], True
    return text, False


def _word(token: str) -> str | None:
    """The bare word if this token is only letters (Joe, (cell), O'Brien), else None. Extension markers aren't words."""
    bare = token.strip(_EDGE_PUNCT).replace("'", "").replace("\u2019", "")
    if bare and bare.isalpha() and token.lower() not in _EXT_TOKENS and bare.lower() not in _EXT_TOKENS:
        return bare.lower()
    return None


def strip_edge_words(text: str) -> tuple[str, bool]:
    """Drop whole words from the two ends of a cell: `Call 202-456-1111`, `202-456-1111 Joe (cell)`.

    Words in the middle are never dropped, so digit groups on either side of a word are never
    joined into a number. Returns (what is left, whether a word other than a label was dropped).
    """
    text = _LABEL_PREFIX.sub("", _PHONE_CONTEXT.sub("", text))
    tokens = text.split()
    i, j = 0, len(tokens)
    while i < j and _word(tokens[i]) is not None:
        i += 1
    while j > i and _word(tokens[j - 1]) is not None:
        j -= 1
    dropped = [_word(t) for t in tokens[:i] + tokens[j:]]
    return " ".join(tokens[i:j]).strip(" ,;:"), any(w not in _LABEL_WORDS for w in dropped)


def normalise_region(region: str | None) -> str | None:
    """Two-letter country for numbers with no country code. None / "" / "none" mean: no default."""
    code = (region or "").strip().upper()
    if code in ("", "NONE"):
        return None
    code = {"UK": "GB"}.get(code, code)
    if code not in phonenumbers.SUPPORTED_REGIONS:
        raise ValueError(f"'{region}' is not a country code openline knows. Use a two-letter code such as US, GB, "
                         "DE or AU, or 'none' if every number has its country code.")
    return code


def _foreign_prefix_allowed(region: str | None) -> bool:
    """May `00...` be read as another country's international dialling prefix?

    Only with no default country, or in North America (+1), where no local number starts with 0 and
    `0044 20...` is how people copy a European number. Everywhere else a leading `00` or `011` that
    isn't the country's own international prefix is as likely a doubled zero or an area code
    (011 is Sheffield, Turin, Sapporo, Sao Paulo), so it is left alone. A country's own prefix
    (00 in Europe, 0011 in Australia, 011 in North America) is handled by libphonenumber itself.
    """
    return region is None or phonenumbers.country_code_for_region(region) == 1


def unfaithful(text: str, num) -> str | None:
    """The last guard: the number we are about to report must be the digits written in the cell.

    Returns a reason if it isn't, else None. This is what stops every "helpful" misreading at once:
    an extension marker whose letters were turned into digits (ext -> 398), an `x` in the middle of
    a number that was silently dropped, a trailing `,44` taken as an extension. Vanity numbers are
    the one exception (their letters ARE the digits) and are checked separately.
    """
    ext = num.extension or ""
    text = text.lstrip(" #")                       # "#9072021234" is a number sign, not an extension
    marked = bool(_EXT_MARK.search(text))
    if marked != bool(ext):
        # a marker with no extension read (0121-2x34-5619), or an extension nobody marked (…1111,44)
        return "letters_in_number" if marked else "unmarked_extension"
    if _LETTER.search(_EXT_MARK.sub(" ", text)):
        return None                                # vanity letters: handled by _vanity_is_stable
    written = phonenumbers.normalize_digits_only(text)
    nsn = phonenumbers.national_significant_number(num)
    national = phonenumbers.normalize_digits_only(
        phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.NATIONAL).split("ext")[0])
    if written.endswith(nsn + ext) or written.endswith(national + ext):
        return None
    if num.country_code == 54 and nsn.startswith("9"):
        # Argentina: a mobile is written "11 15-2345-6789" at home and "+54 9 11 2345-6789" abroad.
        # libphonenumber's rewrite (drop the 15, add the 9) is the country's own rule, not a misreading.
        tail = nsn[1:] + ext
        if any((written[:i] + written[i + 2:]).endswith(tail) for i in range(len(written) - 1) if written[i:i + 2] == "15"):
            return None
    return "digits_do_not_match_cell"


def _vanity_is_stable(text: str, region: str | None) -> bool:
    """A real vanity number is toll-free or premium because of its digits (1-800-...), whatever the
    word spells. If swapping the letters for other digits changes that, the letters were stray text."""
    main = _EXT_WORD.split(text)[0]
    # A word standing on its own between digit groups ("84904 Unit 2") only counts as part of the number
    # when the cell is plainly written as a dialled number: "1 800 SMS 1234", "+1 800 ...".
    if any(_word(t) is not None for t in main.split()) and not re.match(r"\s*(?:\+|1[\s.\-(])", main):
        return False
    for fill in "29":
        try:
            num = phonenumbers.parse(_LETTER.sub(fill, main), region)
        except phonenumbers.NumberParseException:
            return False
        if phonenumbers.number_type(num) not in (T.TOLL_FREE, T.PREMIUM_RATE):
            return False
    return True


def has_letters(text: str) -> bool:
    """Letters left in what is about to be parsed, other than an extension marker."""
    return bool(_LETTER.search(_EXT_WORD.sub(" ", text)))


def _parse(text: str, region: str | None):
    """Return (PhoneNumber, note). Raises NumberParseException when nothing fits."""
    first_error = None
    try:
        num = phonenumbers.parse(text, region)
        if phonenumbers.is_valid_number(num):
            return num, ""
    except phonenumbers.NumberParseException as exc:
        num, first_error = None, exc
    if not text.startswith("+"):
        digits = re.sub(r"\D", "", re.split(r"(?i)(?:ext|x|#)", text)[0])
        # International dialling prefix from another country: 00 (most of the world) or 011 (North America).
        for prefix, idd_region in (("00", "GB"), ("011", "US")):
            # Only when the default country's own numbers can't start this way: 0114... is Sheffield in
            # the UK, so with -r GB it must never be read as "011 + Germany".
            if digits.startswith(prefix) and idd_region != region and _foreign_prefix_allowed(region):
                try:
                    alt = phonenumbers.parse(text, idd_region, keep_raw_input=True)
                except phonenumbers.NumberParseException:
                    continue
                if (alt.country_code_source == phonenumbers.CountryCodeSource.FROM_NUMBER_WITH_IDD
                        and phonenumbers.is_valid_number(alt)):
                    # With a default country this is a reading, not a fact: say so (and it caps confidence).
                    # 00 with no default country is the world's usual prefix. Anything else is a reading,
                    # not a fact: say so (and it caps confidence).
                    return alt, "" if region is None and prefix == "00" else f"read_{prefix}_as_dialling_prefix"
        # A full international number with the plus dropped, as CRMs often export it: 447911123456.
        if len(digits) >= 11 and not digits.startswith("0"):
            try:
                alt = phonenumbers.parse("+" + text.lstrip(), None)
            except phonenumbers.NumberParseException:
                alt = None
            if alt is not None and phonenumbers.is_valid_number(alt):
                if region is None:
                    # No default country was given, so "international without the plus" is the only reading.
                    return alt, "assumed_missing_plus"
                # With a default country this is as likely a typo (one digit too many) as a foreign
                # number, so don't guess: stay invalid and say what it would be with a plus.
                # Only worth saying for bare digits, the way a CRM exports them. A formatted national
                # number with a digit too many would get this hint almost every time, and it would mislead.
                bare = re.fullmatch(r"[\d\s]+", text.strip()) is not None
                hint = f"valid_with_a_plus_as_{phonenumbers.region_code_for_number(alt) or alt.country_code}" if bare else ""
                if num is None:
                    first_error.hint = hint
                    raise first_error
                return num, hint
    if num is None:
        raise first_error
    return num, ""


def company_answer(company_type: str, company: str) -> tuple[str, float, str]:
    """(type, confidence, reason) for a block held by this company. The whole US/Canada judgement is here."""
    name = (company or "").upper()
    if company_type in ("W", "C") and PAGER_NAME.search(name):
        return "unknown", 0.0, "paging_company_block"
    if company_type == "W":
        return "mobile", CONF_NANP_WIRELESS, "original_assignment_wireless_carrier"
    if company_type == "I":
        return "landline", CONF_NANP_INCUMBENT, "original_assignment_incumbent_wireline"
    if company_type == "C":
        if WIRELESS_NAME.search(name):
            # A mobile carrier filed under a competitive-carrier company code (MetroPCS, for one).
            return "mobile", CONF_NANP_WIRELESS_BY_NAME, "original_assignment_wireless_carrier_by_name"
        if VOIP_NAME.search(name):
            return "voip", CONF_NANP_VOIP, "original_assignment_voip_carrier"
        return "landline", CONF_NANP_COMPETITIVE, "original_assignment_competitive_wireline"
    return "unknown", 0.0, "company_type_unknown"


class Checker:
    def __init__(self, default_region: str | None = "US", table: BlockTable | None = None, lookup=None,
                 exact_for: str = "all"):
        """`lookup` is an optional callable(e164) -> dict used for the paid exact mode.

        `exact_for` says which free answers are worth paying to confirm: "all" (every US/Canada
        number and every unknown) or "non-mobile" (skip numbers in wireless-carrier blocks, which
        rarely move to a landline: the cheap way to find landlines that were ported to mobiles).
        """
        if exact_for not in ("all", "non-mobile"):
            raise ValueError("exact_for must be 'all' or 'non-mobile'")
        self.default_region = normalise_region(default_region)
        self.table = table or default_table()
        self.lookup = lookup
        self.exact_for = exact_for
        self._lookup_cache: dict[str, dict] = {}     # one paid lookup per number, however it was written
        self.lookups_made = 0                        # paid lookups that returned (what the user is billed for)
        self.lookups_changed = 0                     # of those, how many gave a different type than the free data
        self.lookups_failed = 0
        self._lookup_failures = 0

    def check(self, raw, region: str | None = None) -> LineResult:
        """Check one cell. Never raises for bad input: one odd cell must not stop a list of 100,000."""
        region = normalise_region(region) if region else self.default_region   # a bad region is the caller's
        try:                                                                   # mistake and does raise
            return self._check(raw, region)
        except Exception as exc:                    # anything about the cell itself: say so, don't crash
            try:
                shown = "" if raw is None else str(raw)[:200]
            except Exception:
                shown = ""
            return _invalid(shown, f"could_not_read ({type(exc).__name__})")

    def _check(self, raw, region: str | None = None) -> LineResult:
        original = "" if raw is None else str(raw)
        text, problem = clean_cell(raw)
        if problem:
            return _invalid(original, problem)
        if not _HAS_DIGIT.search(text):
            return _invalid(original, "not_a_number")
        text, several = first_number(text)
        if _EXT_ONLY.match(text):
            return _invalid(original, "not_a_number")
        core, words_removed = strip_edge_words(text)
        if not _HAS_DIGIT.search(core):
            return _invalid(original, "not_a_number")
        if _DECIMAL_AMOUNT.match(core):                 # 20245611.11 USD, EUR 1.234,56
            return _invalid(original, "looks_like_a_price")
        # Read the cell without its edge words first. Only if that isn't a valid number, read it whole,
        # which is how a spaced vanity number (1 800 555 HELP) gets its letters back.
        attempts = [core] if core == text.strip() else [core, text]
        num = note = failure = None
        for i, attempt in enumerate(attempts):
            try:
                found, found_note = _parse(attempt, region)
            except phonenumbers.NumberParseException as exc:
                failure = failure or exc
                continue
            if phonenumbers.is_valid_number(found) or num is None:
                num, note, text = found, found_note, attempt
                if i > 0:
                    words_removed = False
            if phonenumbers.is_valid_number(found):
                break
        if num is None:
            exc = failure
            reason = {
                phonenumbers.NumberParseException.INVALID_COUNTRY_CODE:
                    "missing_country_code" if not text.startswith("+") and not region else "invalid_country_code",
                phonenumbers.NumberParseException.NOT_A_NUMBER: "not_a_number",
                phonenumbers.NumberParseException.TOO_SHORT_AFTER_IDD: "too_short",
                phonenumbers.NumberParseException.TOO_SHORT_NSN: "too_short",
                phonenumbers.NumberParseException.TOO_LONG: "too_long",
            }.get(exc.error_type, "not_a_number")
            if getattr(exc, "hint", ""):
                reason += "; " + exc.hint
            return _invalid(original, reason)
        if not phonenumbers.is_valid_number(num):
            why = phonenumbers.is_possible_number_with_reason(num)
            reason = {
                phonenumbers.ValidationResult.TOO_SHORT: "too_short",
                phonenumbers.ValidationResult.TOO_LONG: "too_long",
                phonenumbers.ValidationResult.INVALID_COUNTRY_CODE: "invalid_country_code",
                phonenumbers.ValidationResult.INVALID_LENGTH: "wrong_length",
            }.get(why, "not_in_numbering_plan")
            if note:
                reason += "; " + note
            return _invalid(original, reason)

        problem = unfaithful(text, num)
        if problem:
            return _invalid(original, problem)

        e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
        country = phonenumbers.region_code_for_number(num)
        ext = num.extension or None
        ntype = phonenumbers.number_type(num)
        result: LineResult
        if ntype in _RANGE_TYPES:
            kind, conf, reason = _RANGE_TYPES[ntype]
            if num.country_code == 1 and kind in ("mobile", "landline", "voip"):
                # A +1 country whose ranges libphonenumber does separate (Jamaica, Bahamas...). Still the
                # North American plan, so it gets the same caution as a US block answer.
                conf, reason = CONF_NANP_RANGE, reason + "_nanp"
            name = _carrier.name_for_number(num, "en") or None
            result = LineResult(original, True, e164, country, kind, name, "libphonenumber", conf, reason, ext)
        elif ntype == T.FIXED_LINE_OR_MOBILE and num.country_code == 1:
            result = self._nanp(original, e164, country, ext)
        elif ntype == T.FIXED_LINE_OR_MOBILE:
            result = LineResult(original, True, e164, country, "unknown", None, "libphonenumber", 0.0,
                                "country_mixes_mobile_and_landline_ranges", ext)
        else:
            result = LineResult(original, True, e164, country, "unknown", None, "libphonenumber", 0.0,
                                "range_type_unknown", ext)
        if has_letters(text):
            if result.type not in ("toll_free", "premium") or not _vanity_is_stable(text, region):
                # Letters-as-digits is how vanity numbers work (1-800-FLOWERS), and those are toll-free.
                # Anywhere else it is far more likely stray text, so don't turn it into a number.
                return _invalid(original, "letters_in_number")
            result.reason += "; letters_read_as_digits"
        if words_removed:
            result.reason += "; words_removed"
        if several:
            result.reason += "; first_of_several_numbers_in_cell"
        if note:
            result.reason += "; " + note
            result.confidence = min(result.confidence, CONF_GUESSED_PLUS)
        if self.lookup and self.wants_lookup(result):
            result = self._exact(result)
        return result

    def wants_lookup(self, result: LineResult) -> bool:
        """Would exact mode send this number to the paid lookup? Used for the real thing and for estimates."""
        if not result.valid or result.source == "user_lookup":
            return False
        if not (result.source == "nanp_block" or result.type == "unknown"):
            return False                            # a country's ranges already settled it
        return not (self.exact_for == "non-mobile" and result.type == "mobile")

    def _nanp(self, original: str, e164: str, country: str | None, ext: str | None) -> LineResult:
        block = self.table.lookup(e164[2:])

        def out(kind, conf, reason, valid=True, name=None):
            return LineResult(original, valid, e164, country, kind, name, "nanp_block", conf, reason, ext)

        if block.status == "no_data":
            return out("unknown", 0.0, "area_code_not_in_block_data")
        if block.status == "block_not_assigned":
            # An empty thousands block rests on one unofficial source with no block-level cross-check.
            # That is too thin to call a number dead, so say unknown.
            return out("unknown", 0.0, "block_not_assigned_unverified")
        if block.status == "prefix_not_assigned":
            age = self.table.age_days()
            if age is not None and age <= FRESH_DAYS and block.official:
                return out("invalid", CONF_NOT_ASSIGNED, "prefix_not_assigned", valid=False)
            return out("unknown", 0.0, "prefix_not_assigned_unverified" if not block.official
                       else "prefix_not_assigned_in_old_data")
        kind, conf, reason = company_answer(block.company_type, block.company)
        return out(kind, conf, reason, name=block.company or None)

    def _exact(self, free: LineResult) -> LineResult:
        found = self._lookup_cache.get(free.e164)
        if found is None:
            if self._lookup_failures >= MAX_LOOKUP_FAILURES:
                free.reason += "; exact_lookup_skipped_after_failures"
                return free
            try:
                found = self.lookup(free.e164)
            except Exception as exc:               # the paid lookup failing must never lose the free answer
                self._lookup_failures += 1
                self.lookups_failed += 1
                free.reason += f"; exact_lookup_failed ({type(exc).__name__})"
                return free
            self._lookup_failures = 0
            self._lookup_cache[free.e164] = found
            self.lookups_made += 1
            if found.get("type") in TYPES and found.get("type") not in ("unknown", "invalid", free.type):
                self.lookups_changed += 1
        kind = found.get("type")
        if kind not in TYPES or kind in ("unknown", "invalid"):
            free.reason += "; exact_lookup_had_no_answer"
            return free
        # The live lookup settles the line type. It can't settle whether we read the cell right, so the
        # notes about that (words removed, first of several, guessed plus) and the guessed-plus cap stay.
        notes = [n for n in free.reason.split("; ")[1:] if n in _INTERPRETATION_NOTES]
        confidence = min(0.98, CONF_GUESSED_PLUS) if _GUESS_NOTES & set(notes) else 0.98
        reason = "; ".join(["live_lookup_" + found.get("provider", "provider")] + notes)
        return LineResult(free.input, True, free.e164, free.country, kind, found.get("carrier") or free.carrier,
                          "user_lookup", confidence, reason, free.extension)


def check(number, region: str | None = "US") -> LineResult:
    """Check one number offline. `region` is used when the number has no country code."""
    return Checker(region).check(number)


def check_many(numbers, region: str | None = "US", checker: Checker | None = None) -> list[LineResult]:
    checker = checker or Checker(region)
    cache: dict[str, LineResult] = {}
    out = []
    for n in numbers:
        key = "" if n is None else str(n)
        if key not in cache:
            cache[key] = checker.check(n)
        out.append(cache[key])
    return out
