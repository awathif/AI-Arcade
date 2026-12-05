"""Run the Windows developer stack with existing virtual environments and SQLite."""

import argparse
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "player"))
import launcher


def configurations(node, interpreters, values, fake):
    def get(name, default=""):
        return (values.get(name) or "").strip() or default

    def configure(directory, settings, ports, port):
        for name, args, _, env in launcher.service_configs(directory, settings, ports, port):
            if name == "web":
                args[0] = node
                yield name, args, ROOT / "nuxt/.output", env
                continue

            cwd = ROOT / launcher.SERVICES[name][0]
            args[0] = str(interpreters[name])
            env["PYTHONPATH"] = str(ROOT)
            if not fake and name != "gateway":
                for key in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL"):
                    env[key] = get(f"{name.upper()}_{key}", env[key])
                if name == "quiz":
                    env["GOOGLE_API_KEY"] = get("GOOGLE_API_KEY")
            yield name, args, cwd, env

    return configure


def ensure_web(rebuild):
    web = ROOT / "nuxt"
    if not rebuild and (web / ".output/server/index.mjs").is_file():
        return
    npm = shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("npm was not found on PATH.")
    commands = [["run", "build"]]
    if not (web / "node_modules/nuxt/package.json").is_file():
        commands.insert(0, ["ci", "--no-audit", "--no-fund"])
    for command in commands:
        if subprocess.run([npm, *command], cwd=web).returncode:
            raise RuntimeError("Nuxt could not build. See the npm output above.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=3100)
    parser.add_argument("--rebuild-web", action="store_true")
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, launcher.stop_on_signal)
    interpreters = {name: ROOT / name / ".venv/Scripts/python.exe" for name in launcher.SERVICES}
    missing = [name for name, path in interpreters.items() if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing Python environments for {', '.join(missing)}. Run scripts/setup.ps1.")
    node = shutil.which("node.exe")
    if not node:
        raise RuntimeError("Node.js was not found on PATH.")
    env_path = ROOT / ".env"
    if not env_path.is_file():
        raise RuntimeError("Create .env from .env.example and fill in your settings.")
    values = dotenv_values(env_path, encoding="utf-8-sig")
    settings = {
        "provider": "fake" if args.fake else values.get("LLM_PROVIDER") or "fake",
        "model": "fake" if args.fake else values.get("LLM_MODEL") or "fake",
        "key": "" if args.fake else values.get("LLM_API_KEY") or "",
        "base_url": "" if args.fake else values.get("LLM_BASE_URL") or "",
        "jwt_secret": values.get("JWT_SECRET") or "",
        "internal_secret": values.get("INTERNAL_SECRET") or "",
    }
    if len(settings["jwt_secret"].strip().encode()) < 32 or not settings["internal_secret"].strip():
        raise RuntimeError("Set JWT_SECRET (at least 32 bytes) and INTERNAL_SECRET in .env.")

    ensure_web(args.rebuild_web)
    configure = configurations(node, interpreters, values, args.fake)

    def run(directory):
        print("Starting the three game services, gateway, and Nuxt without Docker.")
        with launcher.start_arcade(directory, settings, web_port=args.port, configure=configure,
                                   diagnostics=args.fake) as (site, processes):
            print(f"All three games are ready at {site}")
            if args.check:
                if args.fake:
                    from smoke import check

                    check(site)
                    print("Practice game startup checks passed.")
                return
            print("Keep this window open. Press Ctrl+C to stop.")
            if not args.no_browser:
                launcher.open_browser(site)
            while True:
                for name, process in processes.items():
                    if process.poll() is not None:
                        raise RuntimeError(f"{name} stopped (exit code {process.returncode}).")
                sleep(0.5)

    if args.check:
        with TemporaryDirectory(prefix="arcade-local-check-") as directory:
            run(Path(directory))
    else:
        directory = ROOT / ".local"
        directory.mkdir(exist_ok=True)
        with launcher.single_instance(directory):
            run(directory)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError) as error:
        sys.exit(str(error) if isinstance(error, RuntimeError)
                 else "Could not start AI Arcade. Check the local file permissions and retry.")

