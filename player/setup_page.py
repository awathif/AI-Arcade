"""First-run setup on a private, short-lived loopback address."""

from http.server import BaseHTTPRequestHandler, HTTPServer
from html import escape
import json
import re
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(settings):
    """Check both authorization and access to the requested model with one small request."""
    provider, model, key = (settings[name] for name in ("provider", "model", "key"))
    if provider == "google":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        headers = {"x-goog-api-key": key}
        payload = {"contents": [{"parts": [{"text": "Reply OK."}]}],
                   "generationConfig": {"maxOutputTokens": 128}}
    else:
        url = (settings["base_url"] or "https://api.openai.com/v1") + "/chat/completions"
        headers = {"Authorization": f"Bearer {key}"}
        payload = {"model": model, "messages": [{"role": "user", "content": "Reply OK."}],
                   "max_completion_tokens": 64}
        if provider == "openai-compatible":
            payload["max_tokens"] = payload.pop("max_completion_tokens")

    request = Request(url, data=json.dumps(payload).encode(), method="POST",
                      headers={**headers, "Content-Type": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            result = json.loads(response.read(128_000))
        if not isinstance(result, dict) or not result.get("candidates" if provider == "google" else "choices"):
            return "The provider returned an unexpected response."
    except HTTPError as error:
        error.close()
        return {401: "The provider rejected the key.", 403: "The key cannot use this model.",
                404: "Check the model name and provider URL.",
                429: "The provider rate limit or account quota was reached."}.get(
                    error.code, f"The provider rejected the test (HTTP {error.code}).")
    except (URLError, TimeoutError, ValueError, OSError):
        return "The model provider could not be reached or returned an invalid response."
    return ""


def validate(form):
    def value(name):
        return form.get(name, [""])[0].strip()

    provider, model, key = (value(name) for name in ("provider", "model", "key"))
    if provider not in {"openai", "openai-compatible", "google"}:
        raise ValueError("Choose a model provider.")
    if not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,120}", model) or model.lower() == "fake":
        raise ValueError("Enter a real model name.")
    if not re.fullmatch(r"[\x21-\x7e]{1,512}", key):
        raise ValueError("Enter your API key without spaces.")
    base_url = value("base_url").rstrip("/")
    if provider == "openai-compatible":
        url = urlsplit(base_url)
        if (not base_url or len(base_url) > 400 or url.scheme != "https" or not url.hostname
                or url.username or url.password or url.query or url.fragment):
            raise ValueError("Enter your provider's HTTPS API base URL.")
        try:
            url.port
        except ValueError:
            raise ValueError("Enter a valid provider URL.") from None
    else:
        base_url = ""
    email, app_password = value("smtp_email"), value("smtp_password").replace(" ", "")
    if (email or app_password) and (
        not re.fullmatch(r"[A-Za-z0-9_.+-]{1,100}@gmail\.com", email, re.ASCII)
        or not re.fullmatch(r"[A-Za-z0-9]{16}", app_password)
    ):
        raise ValueError("Enter a Gmail address and its 16-character app password, or leave both blank.")
    return {"provider": provider, "model": model, "key": key, "base_url": base_url,
            "smtp_email": email, "smtp_password": app_password}


def first_run(open_browser, save):
    """Render setup without putting credentials or provider responses in HTML."""
    path = "/" + secrets.token_urlsafe(32)
    tested = None
    saved = False

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(8)
            super().setup()

        def log_message(self, *_):
            pass

        def render(self, message="", *, completed=False):
            if completed:
                form = "<p>Settings saved. The arcade will open in a new tab.</p>"
            elif tested is not None:
                form = (f"<p>{escape(tested['model'])} responded successfully.</p>"
                        f'<form method="post" action="{path}/save">'
                        '<button type="submit">Save and open arcade</button></form>'
                        f'<p><a href="{path}">Change settings</a></p>')
            else:
                form = f'''<form method="post" action="{path}/test" autocomplete="off">
                  <label>Provider<select name="provider">
                    <option value="openai">OpenAI</option><option value="google">Google Gemini</option>
                    <option value="openai-compatible">OpenAI-compatible provider</option>
                  </select></label>
                  <label>Model<input name="model" placeholder="gpt-4o-mini" maxlength="120" required></label>
                  <label>Model API key<input name="key" type="password" autocomplete="new-password" maxlength="512" required></label>
                  <label>API base URL for a compatible provider<input name="base_url" type="url" maxlength="400"></label>
                  <details><summary>Password reset email (optional)</summary>
                    <label>Gmail address<input name="smtp_email" type="email" maxlength="120"></label>
                    <label>Gmail app password<input name="smtp_password" type="password" autocomplete="new-password" maxlength="32"></label>
                  </details>
                  <p>Test key makes one request to your selected model. Your provider may charge for it.</p>
                  <button type="submit">Test key</button>
                </form>'''
            body = f'''<!doctype html><html lang="en"><meta charset="utf-8">
              <meta name="viewport" content="width=device-width, initial-scale=1">
              <title>AI Arcade setup</title><style>
              body{{color:#e9e7f4;background:#131121;font:1rem system-ui;margin:0;padding:2rem 1rem}}
              main{{max-width:32rem;margin:auto;background:#221e35;padding:2rem;border-radius:1rem}}
              label,details,p{{display:block;margin:1rem 0}}
              input,select{{display:block;margin-top:.35rem;width:100%;box-sizing:border-box;padding:.6rem;font:inherit}}
              button{{font:inherit;background:#c2f375;color:#131121;border:0;border-radius:.4rem;padding:.7rem 1rem;cursor:pointer}}
              a{{color:#c2f375}}</style>
              <main><h1>Set up AI Arcade</h1>
              <p>Your credentials are saved in your player settings on this computer.</p>
              <p role="status">{escape(message)}</p>{form}</main></html>'''.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            # Same-origin form posts need the loopback Origin header.
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def trusted(self):
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") == host and origin in {None, f"http://{host}"}
                    and self.headers.get("Sec-Fetch-Site") != "cross-site")

        def do_GET(self):
            nonlocal tested
            if self.path != path or not self.trusted():
                self.send_error(404)
                return
            tested = None
            self.render()

        def do_POST(self):
            nonlocal tested, saved
            if not self.trusted() or self.path not in {path + "/test", path + "/save"}:
                self.send_error(404)
                return
            if self.path.endswith("/save"):
                if tested is None:
                    self.send_error(409)
                    return
                try:
                    save(tested)
                except OSError:
                    self.render("Could not save your settings. Check permissions and try again.")
                    return
                saved = True
                self.render(completed=True)
                return
            tested = None
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("Invalid form size.")
                candidate = validate(parse_qs(self.rfile.read(length).decode(), max_num_fields=8))
            except ValueError as error:
                self.render(str(error))
                return
            failure = probe(candidate)
            if not failure:
                tested = candidate
            self.render(failure)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        open_browser(f"http://{host}{path}")
        while not saved:
            server.handle_request()

