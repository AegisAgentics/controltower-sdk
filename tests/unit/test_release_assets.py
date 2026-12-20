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


def _release_workflow() -> dict:
    import yaml

    return yaml.load((ROOT / ".github/workflows/release.yml").read_text(), Loader=yaml.BaseLoader)


def test_release_workflow_uses_scoped_permissions_and_pinned_actions() -> None:
    import re

    workflow = _release_workflow()
    assert workflow["permissions"] == {}
    for name, job in workflow["jobs"].items():
        permissions = job["permissions"]
        assert permissions["contents"] == ("write" if name == "release" else "read")
        assert ("id-token" in permissions) == (name == "build")
        assert ("attestations" in permissions) == (name == "build")
        assert "environment" not in job
        for step in job["steps"]:
            if "uses" not in step:
                continue
            action, sha = step["uses"].split("@")
            assert action.startswith("actions/")
            assert re.fullmatch(r"[0-9a-f]{40}", sha)
            if action == "actions/checkout":
                assert step["with"]["persist-credentials"] == "false"


def test_release_workflow_keeps_checks_and_gates_github_publication() -> None:
    workflow = _release_workflow()
    assert workflow["on"] == {"push": {"tags": ["v*"]}, "workflow_dispatch": ""}
    jobs = workflow["jobs"]
    assert jobs["build"]["needs"] == "test"
    assert jobs["release"]["needs"] == "build"
    tag_gate = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
    assert jobs["release"]["if"] == tag_gate
    checks = {step.get("run") for step in jobs["test"]["steps"]}
    assert {"pytest -q", "ruff check .", "ruff format --check .", "mypy src"} <= checks
    build_steps = jobs["build"]["steps"]
    assert any(step.get("run") == "python -m build" for step in build_steps)
    assert any(step.get("run") == "python -m twine check dist/*" for step in build_steps)
    attest = next(step for step in build_steps if step.get("id") == "provenance")
    assert attest["if"] == tag_gate
    assert attest["with"]["subject-path"] == "dist/*"
    bundle = next(step for step in build_steps if step.get("name") == "Include provenance bundle")
    assert bundle["if"] == tag_gate
    assert bundle["env"]["BUNDLE_PATH"] == "${{ steps.provenance.outputs.bundle-path }}"
    release = jobs["release"]["steps"][-1]
    assert release["env"]["RELEASE_TAG"] == "${{ github.ref_name }}"
    assert 'gh release create "$RELEASE_TAG" --verify-tag --draft' in release["run"]
    assert 'gh release upload "$RELEASE_TAG" dist/*.whl dist/*.tar.gz' in release["run"]
    assert "dist/provenance.sigstore.json" in release["run"]
    assert 'gh release edit "$RELEASE_TAG" --draft=false' in release["run"]


def test_release_tag_guard_executes_exact_version_comparison(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys
    from zipfile import ZipFile

    build_steps = _release_workflow()["jobs"]["build"]["steps"]
    guard = next(
        step
        for step in build_steps
        if step.get("name") == "Check release tag matches package version"
    )
    assert guard["if"] == "github.event_name == 'push'"
    assert guard["env"]["RELEASE_TAG"] == "${{ github.ref_name }}"
    (tmp_path / "dist").mkdir()
    with ZipFile(tmp_path / "dist/example-0.1.0-py3-none-any.whl", "w") as wheel:
        wheel.writestr("example-0.1.0.dist-info/METADATA", "Version: 0.1.0\n")
    # Execute the workflow's guard, rather than copying its implementation.
    for tag, success in [("v0.1.0", True), ("v0.1.1", False), ("V0.1.0", False)]:
        result = subprocess.run(
            ["bash", "-eu", "-c", guard["run"]],
            cwd=tmp_path,
            env={
                **os.environ,
                "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""),
                "RELEASE_TAG": tag,
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert (result.returncode == 0) is success, result.stderr
