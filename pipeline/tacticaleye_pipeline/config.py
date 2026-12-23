import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def db_path() -> Path:
    return Path(os.environ.get("TACTICALEYE_DB", ROOT / "data" / "tacticaleye.duckdb"))


def data_dir() -> Path:
    """Local clone of the hackathon data repository (never inside this project)."""
    default = ROOT.parent / "stl-hackathon-2026-grid-starter"
    return Path(os.environ.get("STL_DATA_DIR", default))


def model_dir() -> Path:
    return Path(os.environ.get("TACTICALEYE_MODEL", db_path().parent / "model"))


def grid_api_key() -> str:
    key = os.environ.get("GRID_API_KEY", "").strip()
    if not key:
        raise SystemExit("GRID_API_KEY is not set. Copy .env.example to .env and add your key.")
    return key
