"""Pin the pull request cancel behaviour of the CI workflow."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/ci.yml"

PR_GROUP = (
    "${{ github.event_name == 'pull_request' && "
    "format('{0}-pr-{1}', github.workflow, github.event.pull_request.number) || "
    "format('{0}-run-{1}', github.workflow, github.run_id) }}"
)
PR_ONLY_CANCEL = "${{ github.event_name == 'pull_request' }}"


def _load() -> dict[str, Any]:
    # BaseLoader keeps `on` as a string key and expressions as plain strings.
    document = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert isinstance(document, dict)
    return document


def assert_triggers_and_cancel_contract(document: dict[str, Any]) -> None:
    triggers = document["on"]
    assert "pull_request" in triggers
    assert triggers["push"] == {"branches": ["main"]}, (
        "feature branches run through pull_request only"
    )
    concurrency = document["concurrency"]
    assert set(concurrency) == {"group", "cancel-in-progress"}
    # A pull request run shares a group only with runs of the same pull request.
    assert concurrency["group"] == PR_GROUP
    # Every other event gets a group of its own (the run id), so a push to a
    # long-lived branch is never cancelled by, and never cancels, another run.
    assert concurrency["cancel-in-progress"] == PR_ONLY_CANCEL


def test_ci_cancels_only_stale_runs_of_the_same_pull_request() -> None:
    assert_triggers_and_cancel_contract(_load())


def test_ci_rejects_a_group_shared_by_every_event() -> None:
    altered = copy.deepcopy(_load())
    altered["concurrency"]["group"] = "${{ github.workflow }}-${{ github.ref }}"
    with pytest.raises(AssertionError):
        assert_triggers_and_cancel_contract(altered)


def test_ci_rejects_cancelling_push_runs() -> None:
    altered = copy.deepcopy(_load())
    altered["concurrency"]["cancel-in-progress"] = "true"
    with pytest.raises(AssertionError):
        assert_triggers_and_cancel_contract(altered)


def test_ci_rejects_push_on_every_branch() -> None:
    altered = copy.deepcopy(_load())
    altered["on"]["push"] = ""
    with pytest.raises(AssertionError):
        assert_triggers_and_cancel_contract(altered)
