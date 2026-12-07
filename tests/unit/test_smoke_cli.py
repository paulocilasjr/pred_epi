import json
from pathlib import Path
import subprocess
import sys


def test_missing_runtime_reports_block_without_site_packages():
    script = Path(__file__).resolve().parents[2] / "scripts" / "smoke.py"
    result = subprocess.run([sys.executable, "-S", str(script)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 1
    assert json.loads(result.stdout)["passed"] is False
    assert "inference gate NOT passed" in result.stdout
    assert "Traceback" not in result.stderr


def test_help_is_available_without_backend_dependencies():
    script = Path(__file__).resolve().parents[2] / "scripts" / "smoke.py"
    result = subprocess.run([sys.executable, "-S", str(script), "--help"],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0
    assert "--request" in result.stdout
