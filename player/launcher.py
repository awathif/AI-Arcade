"""Launch the installed arcade with private settings and local-only servers."""

from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import secrets
import signal
from socket import socket
import subprocess
import sys
import tempfile
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler
import webbrowser

from setup_page import first_run

INSTALL = Path(__file__).resolve().parent
HOST = "127.0.0.1"
WEB_PORT = 3110
SERVICES = {
    "mystery": (".", "mystery.main"),
    "kitchen": ("kitchen", "main"),
    "quiz": ("quiz", "main"),
    "gateway": (".", "gateway.main"),
}
LOCAL_HTTP = build_opener(ProxyHandler({}))


def data_directory():
    if os.name == "nt":
        return Path(os.environ["LOCALAPPDATA"]) / "AI Arcade"
    return Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local/share")) / "ai-arcade"


@contextmanager
def single_instance(directory):
    with (directory / "launcher.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("AI Arcade is already open. Close the other launcher window first.") from None
        yield


def save_settings(path, settings):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(settings, stream)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def open_browser(url):
    if not webbrowser.open(url, new=2):
        print(f"Open this address in your browser: {url}", flush=True)


def base_env():
    # Construct service credentials separately from the launching shell.
    env = {key: value for key, value in os.environ.items() if not key.startswith((
        "ARCADE_", "LLM_", "OPENAI_", "GOOGLE_", "GEMINI_", "SMTP_", "LANGSMITH_", "LANGCHAIN_",
        "OTEL_", "PYTHON", "NUXT_", "NITRO_", "CREWAI_", "LITELLM_", "ADK_",
    ))}
    env.update(ARCADE_PLAYER="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               OTEL_SDK_DISABLED="true", CREWAI_DISABLE_TELEMETRY="true",
               LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", LITELLM_TELEMETRY="False")
    return env


def reserve_port(stack, port=0):
    sock = stack.enter_context(socket())
    try:
        sock.bind((HOST, port))
    except OSError:
        raise RuntimeError(f"Port {port} is busy. Close the app using it and try again.") from None
    return sock


def service_configs(directory, settings, ports, web_port):
    env = base_env()
    app = INSTALL / "app"
    common = {**env, "INTERNAL_SECRET": settings["internal_secret"], "REDIS_URL": ""}
    urls = {f"{game.upper()}_URL": f"http://{HOST}:{ports[game]}" for game in ("mystery", "kitchen", "quiz")}
    site = f"http://{HOST}:{web_port}"
    mail = bool(settings.get("smtp_email"))
    gateway = {**common, **urls, "JWT_SECRET": settings["jwt_secret"],
               "DATABASE_URL": f"sqlite:///{(directory / 'arcade.sqlite3').as_posix()}",
               "SITE_URL": site, "SECURE_COOKIES": "false", "COOKIE_SAMESITE": "lax",
               "SMTP_ENABLED": "true" if mail else "false", "SMTP_HOST": "smtp.gmail.com",
               "SMTP_PORT": "465", "SMTP_TLS": "ssl", "SMTP_FROM": settings.get("smtp_email", ""),
               "SMTP_USER": settings.get("smtp_email", ""), "SMTP_PASSWORD": settings.get("smtp_password", "")}
    games = {**common, "LLM_PROVIDER": settings["provider"], "LLM_MODEL": settings["model"],
             "LLM_API_KEY": settings["key"], "LLM_BASE_URL": settings["base_url"],
             "MYSTERY_DB_PATH": str(directory / "mystery.sqlite3")}
    for name, (subdir, module) in SERVICES.items():
        service_env = gateway if name == "gateway" else games
        cwd = app / subdir
        import_path = os.pathsep.join(map(str, (cwd, app, INSTALL / "packages" / name)))
        yield name, [sys.executable, "-B", "-m", "uvicorn", f"{module}:app", "--host", HOST,
                     "--port", str(ports[name]), "--no-access-log", "--no-proxy-headers"], cwd, {
                         **service_env, "PYTHONPATH": import_path,
                     }

    node = INSTALL / ("node.exe" if os.name == "nt" else "node")
    yield "web", [str(node), "server/index.mjs"], INSTALL / "web", {
        **env, "NODE_ENV": "production", "NITRO_HOST": HOST, "NITRO_PORT": str(web_port),
        "NUXT_GATEWAY_BASE_URL": f"http://{HOST}:{ports['gateway']}",
    }


def wait_for(url, processes, check):
    deadline = monotonic() + 90
    while monotonic() < deadline:
        for name, process in processes.items():
            if process.poll() is not None:
                raise RuntimeError(f"{name.capitalize()} exited during startup (code {process.returncode}).")
        try:
            with LOCAL_HTTP.open(url, timeout=2) as response:
                if check(response):
                    return
        except (URLError, TimeoutError, OSError, ValueError):
            pass
        sleep(0.25)
    raise RuntimeError("The arcade did not become ready. Close the launcher and try again.")


def healthy(response):
    services = json.load(response).get("services", {})
    return bool(services) and all(services.get(name) == "up" for name in ("mystery", "kitchen", "quiz"))


@contextmanager
def start_arcade(directory, settings, *, web_port=WEB_PORT, diagnostics=False, configure=service_configs):
    processes = {}
    with ExitStack() as stack:
        sockets = {name: reserve_port(stack) for name in SERVICES}
        sockets["web"] = reserve_port(stack, web_port)
        web_port = sockets["web"].getsockname()[1]
        ports = {name: sockets[name].getsockname()[1] for name in SERVICES}
        site = f"http://{HOST}:{web_port}"
        output = None if diagnostics else subprocess.DEVNULL
        try:
            for name, args, cwd, env in configure(directory, settings, ports, web_port):
                sockets[name].close()
                processes[name] = subprocess.Popen(args, cwd=cwd, env=env, stdout=output, stderr=output)
            wait_for(f"http://{HOST}:{ports['gateway']}/api/health", processes, healthy)
            wait_for(site + "/api/health", processes, healthy)
            yield site, processes
        finally:
            for process in reversed(processes.values()):
                if process.poll() is None:
                    process.terminate()
            deadline = monotonic() + 5
            for process in processes.values():
                try:
                    process.wait(timeout=max(0, deadline - monotonic()))
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def stop_on_signal(_signal, _frame):
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, stop_on_signal)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, stop_on_signal)
    if os.name != "nt":
        os.umask(0o077)
    directory = data_directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "settings.json"
    with single_instance(directory):
        if not path.exists() or "--setup" in sys.argv[1:]:
            def save(candidate):
                existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
                save_settings(path, {
                    **candidate,
                    "jwt_secret": existing.get("jwt_secret") or secrets.token_urlsafe(48),
                    "internal_secret": existing.get("internal_secret") or secrets.token_urlsafe(48),
                })

            print("Complete the model setup in your browser. Close this window to cancel.", flush=True)
            first_run(open_browser, save)
        settings = json.loads(path.read_text(encoding="utf-8"))
        print("Starting AI Arcade...", flush=True)
        with start_arcade(directory, settings) as (site, processes):
            print("AI Arcade is running. Close this window to stop it.", flush=True)
            open_browser(site)
            while True:
                for name, process in processes.items():
                    if process.poll() is not None:
                        raise RuntimeError(f"{name.capitalize()} stopped (code {process.returncode}).")
                sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print(f"AI Arcade could not start. {error}" if isinstance(error, RuntimeError)
              else "AI Arcade could not read its player files. Use the AI Arcade Settings shortcut to check setup.",
              file=sys.stderr, flush=True)
        if sys.stdin.isatty():
            input("Press Enter to close.")
        sys.exit(1)

