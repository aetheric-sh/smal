# SMAL development conventions

Use absolute Python imports throughout the repository, including tests and
`__init__.py` re-exports. Import project modules from `smal` (for example,
`from smal.core.diagnostics import SourceSpan`). Ruff enforces this with TID252.

Before writing custom code, check for existing solutions in the repository,
the standard library, and available packages. Reuse a suitable solution when
it meets the project's needs. Existing project dependencies may be used freely.
Ask the user for approval before adding any new dependency.
