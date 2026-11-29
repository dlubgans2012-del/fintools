from pathlib import Path

from backend.config import ROOT
from scripts.check_repository import audit_index, git


def init_repository(path: Path):
    git(path, "init", "-q")
    (path / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())


def test_confidential_paths_are_ignored_and_project_fixtures_are_visible(tmp_path):
    init_repository(tmp_path)
    private = [
        "private.SQLITE3",
        "db-WAL",
        "db-shm",
        "settings.sqlite3-journal",
        "deeper/Imports/bank.CSV",
        "sheet.XLSX",
        "bank.PDF",
        "report.OFX",
        "backup.ZIP",
        "deeper/backups/document.txt",
        "export.json",
        "data.ndjson",
        "ops.LOG.1",
        "dir/id_ed25519",
        "deeper/secrets/config.txt",
        "api.local.yaml",
        "nested/.env",
        "nested/.ENV",
        "nested/EXPORTS/manual.txt",
    ]
    for path in private:
        assert (
            git(tmp_path, "check-ignore", "--no-index", "--", path).decode().strip()
            == path
        )
    for path in (
        "demo/portfolio.json",
        "frontend/package-lock.json",
        "frontend/package.json",
        "frontend/tsconfig.json",
        ".env.example",
    ):
        assert not git(
            tmp_path, "check-ignore", "--no-index", "--", path, accepted=(1,)
        )


def test_index_scanner_checks_forced_paths_and_staged_contents(tmp_path):
    init_repository(tmp_path)
    (tmp_path / "bank.CSV").write_text("synthetic")
    (tmp_path / "renamed.txt").write_bytes(b"SQLite format 3\0")
    (tmp_path / "note.md").write_bytes(b"ghp_" + b"a" * 36)
    git(tmp_path, "add", "-f", "bank.CSV", "renamed.txt", "note.md")
    (tmp_path / "note.md").write_text("working tree is clean")
    assert audit_index(tmp_path) == [
        ("bank.CSV", "private or generated path is tracked"),
        ("note.md", "possible credential"),
        ("renamed.txt", "database, archive or statement signature"),
    ]
