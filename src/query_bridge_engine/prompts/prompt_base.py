from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader


class BasePrompt:
    """Base class for Jinja2-backed prompt templates."""

    template: str | None = None
    template_path: str | None = None

    def __init__(self, **kwargs: Any) -> None:
        self.props = kwargs
        self.template_path = kwargs.get("template_path", self.template_path)
        self._jinja_env: Environment | None = None
        self._jinja_inline_template = None
        self._template_name: str | None = None
        self._template_abs_path: Path | None = None

        if self.template:
            self._jinja_env = self._create_env()
            self._jinja_inline_template = self._jinja_env.from_string(self.template)
        elif self.template_path:
            template_dir, template_name = self._resolve_template(self.template_path)
            self._template_name = template_name
            self._jinja_env = self._create_env(template_dir)
    def _create_env(self, template_dir: str | None = None) -> Environment:
        env = Environment(
            loader=FileSystemLoader(template_dir) if template_dir else None,
            auto_reload=True,
            cache_size=0,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        env.policies["json.dumps_kwargs"] = {"ensure_ascii": False}
        return env

    def _resolve_template(self, template_path: str) -> tuple[str, str]:
        if os.path.isfile(template_path):
            template_file = Path(template_path).resolve()
        else:
            template_file = (Path(__file__).parent / "templates" / template_path).resolve()

        self._template_abs_path = template_file
        return str(template_file.parent), template_file.name

    def _get_template(self):
        if self._jinja_inline_template is not None:
            return self._jinja_inline_template
        if self._jinja_env is None or self._template_name is None:
            raise ValueError("No prompt template configured.")
        return self._jinja_env.get_template(self._template_name)

    @property
    def prompt(self):
        return self._get_template()

    def render(self) -> str:
        rendered = self.prompt.render(**self.props)
        return re.sub(r"\n{3,}", "\n\n", rendered).strip()

    def to_string(self) -> str:
        return self.render()

    def __str__(self) -> str:
        return self.to_string()

    def validate(self, output: str) -> bool:
        return isinstance(output, str)

    def to_json(self) -> dict[str, str]:
        return {"prompt": self.to_string()}
