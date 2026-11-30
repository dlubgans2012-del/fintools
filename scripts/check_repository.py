"""Check the Git index, including paths added with git add -f."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERNS = (
    rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{25,})\b",
    rb"\b(?:(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}|xox[baprs]-[A-Za-z0-9-]{15,}|sk-(?:proj-|live-)?[A-Za-z0-9_-]{24,})\b",
    rb"://[^\s/@:]+:[^\s/@]+@",
)
PRIVATE_HEADERS = (
    b"SQLite format 3\0",
    b"\x37\x7f\x06\x82",
    b"\x37\x7f\x06\x83",
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"7z\xbc\xaf\x27\x1c",
    b"Rar!\x1a\x07",
    b"%PDF-",
    b"\x1f\x8b",
)


def git(root: Path, *args: str, data: bytes | None = None, accepted=(0,)) -> bytes:
    result = subprocess.run(
        ["git", *args], cwd=root, input=data, stdout=subprocess.PIPE, check=False
    )
    if result.returncode not in accepted:
        result.check_returncode()
    return result.stdout


def audit_index(root: Path) -> list[tuple[str, str]]:
    entries = git(root, "ls-files", "--stage", "-z").split(b"\0")[:-1]
    files = {}
    problems = []
    for entry in entries:
        header, name = entry.split(b"\t", 1)
        mode, blob, stage = header.split()
        if stage != b"0" or mode not in (b"100644", b"100755"):
            problems.append(
                (name.decode(errors="replace"), "unmerged or non-regular entry")
            )
        else:
            files[name] = blob.decode("ascii")

    if not files:
        return problems
    ignored = git(
        root,
        "check-ignore",
        "--no-index",
        "--stdin",
        "-z",
        data=b"\0".join(files) + b"\0",
        accepted=(0, 1),
    )
    excluded = set(ignored.split(b"\0"))
    for name, blob in files.items():
        path = name.decode(errors="replace")
        if name in excluded:
            problems.append((path, "private or generated path is tracked"))
            continue
        content = git(root, "cat-file", "blob", blob)
        if content.startswith(PRIVATE_HEADERS):
            problems.append((path, "database, archive or statement signature"))
        elif any(re.search(pattern, content) for pattern in SECRET_PATTERNS):
            problems.append((path, "possible credential"))
    return problems


if __name__ == "__main__":
    findings = audit_index(ROOT)
    for name, reason in findings:
        print(f"{name!r}: {reason}")
    if findings:
        raise SystemExit(1)
    print("Git index privacy check passed.")
