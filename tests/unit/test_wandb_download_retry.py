"""Regression tests for transient W&B artifact download failures."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import wandb

from agentic_monitoring.agent.training.utilities.llm_utility_tools import (
    retrieve_experiment,
)


def make_run(download):
    return SimpleNamespace(file=Mock(return_value=SimpleNamespace(download=download)))


def test_download_recovers_after_temporary_busy_error(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(retrieve_experiment.time, "sleep", sleep)

    result = SimpleNamespace(name="results.json")
    download = Mock(
        side_effect=[
            wandb.errors.CommError(
                "The service process is busy and did not respond in time."
            ),
            result,
        ]
    )

    run = make_run(download)

    actual = retrieve_experiment._download_wandb_file_with_retry(
        run, "results.json", root="/tmp", replace=True
    )

    assert actual is result
    assert download.call_count == 2
    assert run.file.call_count == 2
    download.assert_called_with(root="/tmp", replace=True)
    sleep.assert_called_once_with(1)


def test_download_stops_after_three_transient_failures(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(retrieve_experiment.time, "sleep", sleep)

    download = Mock(
        side_effect=wandb.errors.CommError(
            "The service process is busy and did not respond in time."
        )
    )
    run = make_run(download)

    with pytest.raises(wandb.errors.CommError, match="busy"):
        retrieve_experiment._download_wandb_file_with_retry(
            run, "results.json", root="/tmp", replace=True
        )

    assert download.call_count == 3
    assert sleep.call_args_list == [
        ((1,), {}),
        ((2,), {}),
    ]


def test_download_does_not_retry_nontransient_errors(monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(retrieve_experiment.time, "sleep", sleep)

    download = Mock(
        side_effect=wandb.errors.CommError("Permission denied: HTTP 403")
    )

    with pytest.raises(wandb.errors.CommError, match="Permission denied"):
        retrieve_experiment._download_wandb_file_with_retry(
            make_run(download), "results.json"
        )

    assert download.call_count == 1
    sleep.assert_not_called()
