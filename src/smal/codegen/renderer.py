"""Deterministic rendering of packaged and user-supplied source templates."""

from pathlib import Path

from jinja2 import (
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    PackageLoader,
    StrictUndefined,
    TemplateError,
    TemplateSyntaxError,
)


def template_environment(package: str) -> Environment:
    """Load trusted backend templates and fail on missing model attributes."""
    return Environment(
        loader=PackageLoader(package),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def render_custom(package: str, path: Path, **context: object) -> str:
    """Load the explicit file locally, preferring packaged names for imports."""
    env = template_environment(package)
    local = FileSystemLoader(path.parent)
    env.loader = ChoiceLoader([env.loader, local])
    try:
        # Load directly so even a file named machine.h.j2 can include the built-in.
        return local.load(env, path.name).render(**context)
    except TemplateSyntaxError as error:
        raise TemplateError(f"{error.filename or path}:{error.lineno}: {error.message}") from error
    except Exception as error:
        # Jinja expressions can also raise native Python exceptions during rendering.
        raise TemplateError(f"{path}: {error}") from error
