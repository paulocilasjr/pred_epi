import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from workers.common import artifacts  # noqa: E402


def test_scratch_directory_is_not_published_as_evidence(tmp_path):
    (tmp_path / "tmp").mkdir()
    (tmp_path / "tmp" / "scratch.bin").write_bytes(b"x" * 10)
    (tmp_path / "tmp" / "link").symlink_to(tmp_path) if hasattr(Path, "symlink_to") and sys.platform != "win32" else None
    (tmp_path / "raw.csv").write_text("a,b\n")
    assert [item["path"] for item in artifacts(tmp_path)] == ["raw.csv"]
