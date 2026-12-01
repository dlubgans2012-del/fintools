"""Entry points shared by the PowerShell and Bash launchers."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def npm(*args: str, env: dict[str, str] | None = None) -> None:
    executable = "npm.cmd" if os.name == "nt" else "npm"
    if shutil.which(executable) is None or shutil.which("node") is None:
        raise SystemExit("Node.js 24 LTS and npm are required in PATH.")
    subprocess.run([executable, *args], cwd=FRONTEND, env=env, check=True)


def install(browser: bool) -> None:
    if sys.version_info < (3, 12):
        raise SystemExit("Python 3.12 or newer is required.")
    if not shutil.which("node") or not shutil.which(
        "npm.cmd" if os.name == "nt" else "npm"
    ):
        raise SystemExit("Node.js 24 LTS and npm are required in PATH.")
    manifest = "requirements-dev.txt" if browser else "requirements.txt"
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", f"backend/{manifest}"],
        cwd=ROOT,
        check=True,
    )
    npm("ci", "--no-audit", "--no-fund")
    npm("run", "build")
    if browser and not os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"):
        npm("exec", "--", "playwright", "install", "chromium")


def run(port: int) -> None:
    if not (FRONTEND / "dist" / "index.html").is_file():
        raise SystemExit(
            "Сначала запустите скрипт установки / Run the install script first."
        )
    import uvicorn

    uvicorn.run(
        "backend.main:create_app",
        factory=True,
        host="127.0.0.1",
        port=port,
        access_log=False,
    )


def test() -> None:
    env = {
        **os.environ,
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    }
    for validator in ("verify_package.py", "verify_expected_results.py"):
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "docs/financial_methodology/verification" / validator),
            ],
            cwd=ROOT,
            env={**env, "PYTHONIOENCODING": "utf-8"},
            check=True,
        )
    npm("run", "typecheck")
    npm("run", "build")
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "backend/tests", "tests/test_api.py"],
        cwd=ROOT,
        check=True,
    )
    npm("run", "test:e2e", env=env)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install").add_argument("--with-tests", action="store_true")
    commands.add_parser("run").add_argument("--port", type=int, default=4173)
    commands.add_parser("test")
    args = parser.parse_args()

    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    try:
        if args.command == "install":
            install(args.with_tests)
        elif args.command == "run":
            run(args.port)
        else:
            test()
    except subprocess.CalledProcessError as error:
        print(
            f"Capital Atlas {args.command} failed (exit {error.returncode}).",
            file=sys.stderr,
        )
        raise SystemExit(error.returncode) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
