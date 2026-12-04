import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from openline.checker import Checker
from openline.lookup import LookupNotConfigured, twilio_from_env

SEEN = []


class FakeTwilio(BaseHTTPRequestHandler):
    answers = {}

    def do_GET(self):
        SEEN.append((self.path, self.headers.get("Authorization")))
        number = self.path.split("/")[-1].split("?")[0].replace("%2B", "+")
        if number not in self.answers:
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps({"phone_number": number, "line_type_intelligence": self.answers[number]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def twilio():
    SEEN.clear()
    server = HTTPServer(("127.0.0.1", 0), FakeTwilio)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v2/PhoneNumbers/"
    server.shutdown()


ENV = {"TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "secret"}


def test_no_key_means_not_configured():
    for env in ({}, {"TWILIO_ACCOUNT_SID": "AC"}, {"TWILIO_AUTH_TOKEN": "t"}):
        with pytest.raises(LookupNotConfigured):
            twilio_from_env(env)


@pytest.mark.parametrize("twilio_type,ours", [
    ("mobile", "mobile"), ("landline", "landline"), ("fixedVoip", "voip"), ("nonFixedVoip", "voip"),
    ("tollFree", "toll_free"), ("premium", "premium"), ("sharedCost", "premium"),
    ("personal", "unknown"), ("pager", "unknown"), ("voicemail", "unknown"), ("uan", "unknown"),
    ("unknown", "unknown"), (None, "unknown"),
])
def test_twilio_type_mapping(twilio, twilio_type, ours):
    FakeTwilio.answers = {"+19072001234": {"type": twilio_type, "carrier_name": "T-Mobile USA, Inc."}}
    found = twilio_from_env(ENV, base_url=twilio)("+19072001234")
    assert found == {"type": ours, "carrier": "T-Mobile USA, Inc.", "provider": "twilio"}


def test_no_environment_variable_can_redirect_the_key(twilio, monkeypatch):
    """The Twilio key must only ever go to Twilio. Nothing is sent in this test: urlopen is replaced."""
    import io
    import urllib.request
    urls = []

    def fake_urlopen(req, timeout=None):
        urls.append(req.full_url)
        return io.BytesIO(b'{"line_type_intelligence": {"type": "mobile"}}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    env = dict(ENV, OPENLINE_TWILIO_URL=twilio, TWILIO_URL=twilio, TWILIO_BASE_URL=twilio, OPENLINE_LOOKUP_URL=twilio)
    twilio_from_env(env)("+19072001234")
    assert urls == ["https://lookups.twilio.com/v2/PhoneNumbers/+19072001234?Fields=line_type_intelligence"]
    assert SEEN == []


def test_request_shape_and_auth(twilio):
    FakeTwilio.answers = {"+19072001234": {"type": "mobile"}}
    twilio_from_env(ENV, base_url=twilio)("+19072001234")
    path, auth = SEEN[0]
    assert path.endswith("+19072001234?Fields=line_type_intelligence") or path.endswith("%2B19072001234?Fields=line_type_intelligence")
    assert auth == "Basic " + base64.b64encode(b"ACtest:secret").decode()


def test_end_to_end_ported_number(twilio, table):
    FakeTwilio.answers = {"+19072001234": {"type": "mobile", "carrier_name": "T-Mobile USA, Inc."}}
    c = Checker("US", table=table, lookup=twilio_from_env(ENV, base_url=twilio))
    r = c.check("907-200-1234")
    assert (r.type, r.source, r.confidence) == ("mobile", "user_lookup", 0.98)
    # a number Twilio doesn't know: HTTP error -> the free answer survives
    r = c.check("907-202-1234")
    assert (r.type, r.source) == ("mobile", "nanp_block") and "exact_lookup_failed" in r.reason
    # numbers already settled by ranges never reach Twilio
    c.check("+447911123456")
    assert len(SEEN) == 2
