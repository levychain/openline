"""Optional exact mode: a live, port-aware lookup paid for by the user, with the user's own key.

Off by default. This is the only code in openline that sends a phone number anywhere.
It needs TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in the environment and calls Twilio's
Lookup API (Line Type Intelligence). Twilio bills the account that owns the key.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.parse
import urllib.request

TWILIO_URL = "https://lookups.twilio.com/v2/PhoneNumbers/"

_TWILIO_TYPES = {
    "mobile": "mobile",
    "landline": "landline",
    "fixedVoip": "voip",
    "nonFixedVoip": "voip",
    "tollFree": "toll_free",
    "premium": "premium",
    "sharedCost": "premium",
}


class LookupNotConfigured(RuntimeError):
    pass


def twilio_from_env(env=None, base_url: str | None = None, timeout: float = 15):
    """Return a callable(e164) -> {"type", "carrier", "provider"}, or raise LookupNotConfigured."""
    env = os.environ if env is None else env
    sid, token = env.get("TWILIO_ACCOUNT_SID"), env.get("TWILIO_AUTH_TOKEN")
    if not sid or not token:
        raise LookupNotConfigured(
            "Exact mode needs your own Twilio key: set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN. "
            "Twilio charges your account per lookup. Without them openline stays free and offline."
        )
    base = base_url or TWILIO_URL      # base_url exists for the tests; no environment variable can redirect the key
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()

    def lookup(e164: str) -> dict:
        url = base + urllib.parse.quote(e164, safe="+") + "?Fields=line_type_intelligence"
        req = urllib.request.Request(url, headers={"Authorization": "Basic " + auth, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        lti = body.get("line_type_intelligence") or {}
        return {
            "type": _TWILIO_TYPES.get(lti.get("type") or "", "unknown"),
            "carrier": lti.get("carrier_name") or None,
            "provider": "twilio",
        }

    return lookup
