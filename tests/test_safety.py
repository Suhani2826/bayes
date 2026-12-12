"""The AI's scene code is checked before it runs: allowed things pass, dangerous things are blocked."""
import pytest

from server.render import check_code, extract_code

OK = """from manim import *
from kit import *
import numpy as np

class Scene1(Scene):
    def construct(self):
        self.play(Write(title_text("Hi")))
"""


def test_good_scene_passes():
    assert check_code(OK, "Scene1") is None


@pytest.mark.parametrize("bad", [
    "import os",
    "import subprocess",
    "from pathlib import Path",
    "open('/etc/passwd').read()",
    "exec('1')",
    "eval('1')",
    "__import__('os')",
    "getattr(Scene, 'x')",
    "Scene.__subclasses__()",
])
def test_dangerous_code_is_blocked(bad):
    code = OK.replace("        self.play(Write(title_text(\"Hi\")))", f"        {bad}") if not bad.startswith(("import", "from")) \
        else OK.replace("import numpy as np", bad)
    assert check_code(code, "Scene1") is not None


def test_missing_class_is_reported():
    assert check_code(OK, "Scene2") is not None


def test_extract_code_from_markdown():
    assert extract_code("Here you go:\n```python\nx = 1\n```\n").strip() == "x = 1"
