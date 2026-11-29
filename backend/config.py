import os
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


def default_data_dir() -> Path:
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        return (
            Path(local) if local else Path.home() / "AppData" / "Local"
        ) / "CapitalAtlas"
    xdg = os.environ.get("XDG_DATA_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "share") / "capital-atlas"


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CAPITAL_ATLAS_", env_file=ROOT / ".env", extra="ignore"
    )

    data_dir: Path = Field(default_factory=default_data_dir)

    def database_path(self) -> Path:
        directory = self.data_dir.expanduser()
        if not directory.is_absolute():
            raise ValueError("CAPITAL_ATLAS_DATA_DIR must be absolute")
        directory = directory.resolve()
        if directory.is_relative_to(ROOT):
            raise ValueError("CAPITAL_ATLAS_DATA_DIR must be outside the repository")
        return directory / "settings.sqlite3"
