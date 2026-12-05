"""Stage a portable player tree using build-machine Python, Node and an embedded Python runtime."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("gateway", "mystery", "kitchen", "quiz")
WINDOWS = os.name == "nt"


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True)


def copy_modules(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for module in source.glob("*.py"):
        if not module.name.startswith(("test_", "conftest")):
            shutil.copy2(module, target / module.name)


def copy_payload(target):
    app = target / "app"
    for name in (*SERVICES, "shared"):
        copy_modules(ROOT / name, app / name)
    copy_modules(ROOT / "quiz/quiz_agents", app / "quiz/quiz_agents")
    (app / "harness").mkdir()
    shutil.copy2(ROOT / "harness/guard.py", app / "harness/guard.py")
    shutil.copytree(ROOT / "mystery/data", app / "mystery/data")
    for name in ("launcher.py", "setup_page.py"):
        shutil.copy2(ROOT / "player" / name, target / name)


def install_dependencies(target):
    for name in SERVICES:
        service = ROOT / name
        requirements = [str(service)] if name == "mystery" else ["-r", str(service / "requirements.txt")]
        run(sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile",
            "--target", str(target / "packages" / name), str(ROOT / "shared"), *requirements)


def stage(runtime, target):
    node = subprocess.check_output(["node", "-p", "process.execPath"], text=True).strip()
    node = Path(node).resolve()
    target.mkdir(parents=True, exist_ok=False)
    shutil.copytree(runtime, target / "runtime", symlinks=not WINDOWS,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "pip-cache"))
    python = target / ("runtime/python.exe" if WINDOWS else "runtime/bin/python3")
    run(str(python), "-B", "-c", "import sqlite3, ssl, sys; assert sys.version_info[:2] == (3, 12)")
    shutil.copy2(node, target / node.name)
    for directory in (node.parent, node.parent.parent):
        license_file = directory / "LICENSE"
        if license_file.is_file():
            shutil.copy2(license_file, target / "node-LICENSE.txt")
            break
    copy_payload(target)
    install_dependencies(target)
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not npm:
        raise SystemExit("Node and npm are required on the build machine.")
    run(npm, "ci", cwd=ROOT / "nuxt")
    run(npm, "run", "build", cwd=ROOT / "nuxt")
    shutil.copytree(ROOT / "nuxt/.output", target / "web")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True, help="Root of portable CPython 3.12 (uv-managed)")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the player payload")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("Use build-machine Python 3.12 to install matching native dependencies.")
    stage(args.runtime.resolve(), args.output.resolve())

