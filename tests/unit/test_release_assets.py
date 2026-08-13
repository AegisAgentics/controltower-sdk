"""Release-readiness asset tests."""

from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_release_assets_document_safe_opt_in_usage() -> None:
    """Keep executable examples, opt-in coverage, and guarded publishing discoverable."""
    required_files = (
        ROOT / "tests/integration/conftest.py",
        ROOT / "tests/integration/test_local_api_lifecycle.py",
        ROOT / "examples/ingest_and_retrieve.py",
        ROOT / "examples/manage_group.py",
        ROOT / "CHANGELOG.md",
        ROOT / ".github/workflows/release.yml",
    )

    assert all(path.is_file() for path in required_files)
    readme = (ROOT / "README.md").read_text()
    assert "AEGIS_SDK_TEST_API_KEY" in readme
    assert "archive" in readme.lower()
    assert "support collection archival" in readme
