from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def claude_dir_with_fixture(tmp_path: Path) -> Path:
    proj = tmp_path / "projects" / "demo"
    proj.mkdir(parents=True)
    (proj / "session.jsonl").write_text(
        (FIXTURES / "multi_session.jsonl").read_text()
    )
    return tmp_path
