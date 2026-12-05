"""Exercise the staged player bundle without a provider key."""

import http.cookiejar
import json
from pathlib import Path
import secrets
from queue import Queue
from threading import Thread
from unittest.mock import patch
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request


def check_setup(directory):
    from launcher import save_settings
    from setup_page import first_run

    client = build_opener(ProxyHandler({}))
    addresses = Queue()
    settings_path = directory / "settings.json"
    with patch("setup_page.probe", side_effect=["The provider rejected the key.", ""]):
        thread = Thread(target=first_run,
                        args=(addresses.put, lambda candidate: save_settings(settings_path, candidate)), daemon=True)
        thread.start()
        url = addresses.get(timeout=5)
        with client.open(url, timeout=5) as page:
            assert b"Test key" in page.read()
            assert page.headers["Referrer-Policy"] == "same-origin"
        browser_headers = {"Origin": f"http://{urlsplit(url).netloc}", "Sec-Fetch-Site": "same-origin"}
        payload = urlencode({"provider": "openai", "model": "gpt-4o-mini", "key": "synthetic-key"}).encode()
        for notice in (b"provider rejected the key", b"responded successfully"):
            with client.open(Request(url + "/test", data=payload, headers=browser_headers), timeout=5) as page:
                body = page.read()
                assert notice in body and b"synthetic-key" not in body
            assert not settings_path.exists()
        try:
            client.open(Request(url + "/save", data=b"", headers={"Origin": "https://example.com"}), timeout=5)
            raise AssertionError("Cross-origin setup request was accepted.")
        except HTTPError as error:
            assert error.code == 404
            error.close()
        with client.open(Request(url + "/save", data=b"", headers=browser_headers), timeout=5) as page:
            assert b"Settings saved" in page.read()
        thread.join(timeout=5)
        assert json.loads(settings_path.read_text(encoding="utf-8"))["key"] == "synthetic-key"
        assert not thread.is_alive()

def check(site):
    jar = http.cookiejar.CookieJar()
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(jar))

    def api(path, body=None):
        request = Request(site + "/api/" + path, data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
        with client.open(request, timeout=35) as response:
            return json.load(response)

    assert api("health")["password_reset"] is False
    credentials = {"email": "local-smoke@example.org", "password": "Only-A-Smoke-Test-474"}
    assert api("auth/register", {**credentials, "password_again": credentials["password"], "username": "arcade_smoke"})
    api("auth/login", credentials)
    assert api("games/mystery/games", {})
    assert api("games/kitchen/orders", {"ingredients": ["rice", "carrot", "chicken"]})["job_id"]
    assert api("games/quiz/games", {"topic": "science"})["id"]


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    from launcher import start_arcade

    settings = {"provider": "fake", "model": "fake", "key": "", "base_url": "",
                "jwt_secret": secrets.token_urlsafe(48), "internal_secret": secrets.token_urlsafe(48)}
    with TemporaryDirectory(prefix="arcade-player-") as scratch:
        check_setup(Path(scratch))
        with start_arcade(Path(scratch), settings, web_port=0, diagnostics=True) as (site, _):
            check(site)
    print("Player bundle smoke test passed.")

