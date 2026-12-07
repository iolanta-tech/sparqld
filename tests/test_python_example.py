"""Run the Python integration example shown in the documentation."""

import subprocess
import sys
from pathlib import Path


def test_python_example() -> None:
    example = Path(__file__).resolve().parents[1] / 'docs/examples/python'
    completed = subprocess.run(
        [sys.executable, str(example / 'query.py')],
        check=True,
        capture_output=True,
        text=True,
    )
    assert completed.stdout == (example / 'result.txt').read_text()
