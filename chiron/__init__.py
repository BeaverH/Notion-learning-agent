"""Development shim for running `python -m chiron.cli` from the repo root."""

from pathlib import Path

_src_package = Path(__file__).resolve().parent.parent / "src" / "chiron"
if _src_package.exists():
    __path__.append(str(_src_package))
