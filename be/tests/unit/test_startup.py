import os
import shutil
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / "app"


def test_a_missing_variable_stops_the_server_with_one_line(tmp_path: Path) -> None:
    # The copy looks for .env in tmp_path, so a developer's be/.env cannot supply the value.
    shutil.copytree(APP_DIR, tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    dropped = {"DATABASE_URL", "PYTHONSAFEPATH"}
    env = {name: value for name, value in os.environ.items() if name.upper() not in dropped}
    env["APP_URL"] = "http://app.test"

    result = subprocess.run(
        [sys.executable, "-m", "app", "--port", "0"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 1
    assert result.stderr == "Missing or invalid environment variables: DATABASE_URL\n"
