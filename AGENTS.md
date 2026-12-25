# SMAL development conventions

Use absolute Python imports throughout the repository, including tests and
`__init__.py` re-exports. Import project modules from `smal` (for example,
`from smal.core.diagnostics import SourceSpan`). Ruff enforces this with TID252.
