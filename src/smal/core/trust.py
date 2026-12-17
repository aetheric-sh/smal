"""User-local approvals for workspace Python sources."""

from __future__ import annotations

from hashlib import sha256
from importlib import metadata
from pathlib import Path
from tempfile import NamedTemporaryFile

from platformdirs import user_data_path
from pydantic import BaseModel, ConfigDict, Field


def trust_path() -> Path:
    """Keep approvals separate from project manifests and cached preferences."""
    return user_data_path("smal", appauthor=False) / "trust.json"


def resolve_entry(name: str) -> metadata.EntryPoint:
    """Require an unambiguous installed provider without importing it."""
    matches = list(metadata.entry_points(group="smal.plugins", name=name))
    if len(matches) != 1:
        raise ValueError(f"Expected one smal.plugins entry point named {name!r}, found {len(matches)}")
    return matches[0]


def entry_identity(source: metadata.EntryPoint) -> str:
    """Pin installed provider metadata, including the target factory."""
    if source.dist is None or not source.dist.name or not source.dist.version:
        raise ValueError(f"Missing distribution metadata for {source.name!r}")
    return f"{source.dist.name}=={source.dist.version} {source.value}"


class TrustStore(BaseModel):
    """Persistent grants. Session flags are never written here."""

    model_config = ConfigDict(extra="forbid")
    files: dict[str, str] = Field(default_factory=dict)
    entry_points: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def read(cls) -> TrustStore:
        """Treat a missing store as empty."""
        try:
            return cls.model_validate_json(trust_path().read_bytes())
        except FileNotFoundError:
            return cls()

    def save(self) -> None:
        """Replace the previous JSON atomically with a private file."""
        path = trust_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(self.model_dump_json(indent=2).encode())
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    def reviewed_bytes(self, path: Path, session: frozenset[Path]) -> bytes:
        """Check the exact bytes that will be executed."""
        if path in session:
            return path.read_bytes()
        digest = self.files.get(str(path))
        if digest is None:
            raise PermissionError(f"Untrusted file. Review it before using --trust-plugin {path}")
        content = path.read_bytes()
        if sha256(content).hexdigest() != digest:
            raise PermissionError(f"File changed since approval. Review it again before using trust add {path}")
        return content

    def check_entry(self, source: metadata.EntryPoint, session: frozenset[str]) -> None:
        """Require a session grant or matching installed metadata."""
        if source.name not in session and self.entry_points.get(source.name) != entry_identity(source):
            raise PermissionError(f"Untrusted entry point. Review it before using --trust-entry-point {source.name}")
