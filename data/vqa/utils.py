import os
import re
from pathlib import Path


def get_dataset_dir(output_dir: str | Path | None = None) -> Path:
    if output_dir is None:
        output_dir = os.getenv("VQA_DATASET_DIR") or "dataset"
    return Path(output_dir)


def get_split_name(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"\.batch-[0-9a-f]{32}$", "", name)
    return name.split("_2025-", maxsplit=1)[0]


def find_blueprints_dir() -> Path:
    """Walk up the directory tree until we find .fle directory."""
    current = Path.cwd()

    while current != current.parent:
        fle_dir = current / ".fle"
        if fle_dir.exists() and fle_dir.is_dir():
            return fle_dir / "blueprints"
        current = current.parent

    # Fallback - return the path even if it doesn't exist
    return Path.cwd() / ".fle" / "blueprints"
