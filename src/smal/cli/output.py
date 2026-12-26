"""Shared output handling for single-file CLI artifacts."""

from pathlib import Path
from tempfile import TemporaryDirectory


def write_output(path: Path, source: Path, content: str) -> None:
    """Replace a regular file atomically without overwriting the input machine."""
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.samefile(source))):
        raise OSError(f"{path}: choose a regular output file distinct from the input machine")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / "output"
        staged.write_text(content, encoding="utf-8", newline="\n")
        staged.replace(path)
