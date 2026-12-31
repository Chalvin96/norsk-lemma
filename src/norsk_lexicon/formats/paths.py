"""Repository location shared by policy resources and workspace defaults."""

from pathlib import Path

K_REPO_ROOT = Path(__file__).resolve().parents[3]
K_PACKAGED_EDITORIAL = Path(__file__).resolve().parents[1] / "resources" / "editorial"


def editorial_file(name: str) -> Path:
    """Locate an editorial decision file in the checkout, or in the wheel when installed."""
    if (K_REPO_ROOT / "pyproject.toml").is_file():
        return K_REPO_ROOT / "data" / "editorial" / name
    return K_PACKAGED_EDITORIAL / name
