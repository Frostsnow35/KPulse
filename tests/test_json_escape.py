import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_json_string_escape_writes_valid_json_string(tmp_path):
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("a C compiler is required")
    binary = tmp_path / "json_escape_test"
    subprocess.run(
        [compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT),
         str(ROOT / "tests/test_json_escape.c"), str(ROOT / "collector/json.c"), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
