import math

import httpx
import pytest

from aegis_controltower import ClientConfig, ConfigurationError, RetryPolicy


def test_constructor_values_override_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_CONTROLTOWER_API_KEY", "aegis_sdk_environment")
    monkeypatch.setenv("AEGIS_CONTROLTOWER_BASE_URL", "https://environment.invalid/")

    config = ClientConfig(
        api_key="aegis_sdk_constructor",
        base_url="https://constructor.example///",
    )

    assert config.api_key.get_secret_value() == "aegis_sdk_constructor"
    assert config.base_url == "https://constructor.example"
    assert config.endpoint == "https://constructor.example/v1/sdk/graphql"


def test_environment_values_are_used_when_constructor_omits_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AEGIS_CONTROLTOWER_API_KEY", "aegis_sdk_environment")
    monkeypatch.setenv("AEGIS_CONTROLTOWER_BASE_URL", "https://environment.example///")

    config = ClientConfig()

    assert config.api_key.get_secret_value() == "aegis_sdk_environment"
    assert config.endpoint == "https://environment.example/v1/sdk/graphql"


def test_missing_api_key_raises_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AEGIS_CONTROLTOWER_API_KEY", raising=False)

    with pytest.raises(ConfigurationError, match="API key"):
        ClientConfig()


@pytest.mark.parametrize("api_key", ["", "portal_token", "Bearer aegis_sdk_value"])
def test_api_key_requires_sdk_prefix(api_key: str) -> None:
    with pytest.raises(ConfigurationError, match="aegis_sdk_"):
        ClientConfig(api_key=api_key)


def test_default_endpoint_and_timeout_phases_are_finite() -> None:
    config = ClientConfig(api_key="aegis_sdk_value")

    assert config.endpoint == "https://api.2.aegisagentics.com/v1/sdk/graphql"
    assert isinstance(config.timeout, tuple)
    assert all(value is not None and math.isfinite(value) and value > 0 for value in config.timeout)


def test_timeout_phases_cannot_be_mutated_after_configuration() -> None:
    supplied_timeout = httpx.Timeout(60.0, connect=10.0)
    config = ClientConfig(api_key="aegis_sdk_value", timeout=supplied_timeout)

    supplied_timeout.read = float("inf")

    assert config.timeout == (10.0, 60.0, 60.0, 60.0)
    assert config.httpx_timeout.read == 60.0
    with pytest.raises(TypeError):
        config.timeout[0] = 1.0  # type: ignore[index]


@pytest.mark.parametrize("timeout", [float("inf"), float("nan"), 0.0, -1.0])
def test_timeout_rejects_non_finite_or_non_positive_values(timeout: float) -> None:
    with pytest.raises(ConfigurationError, match="timeout"):
        ClientConfig(api_key="aegis_sdk_value", timeout=timeout)


@pytest.mark.parametrize("timeout", [(10.0, "bad", 60.0, 60.0), [10.0, None, 60.0, 60.0]])
def test_timeout_rejects_nonnumeric_phase_values_as_configuration_errors(timeout: object) -> None:
    with pytest.raises(ConfigurationError, match="timeout"):
        ClientConfig(api_key="aegis_sdk_value", timeout=timeout)


def test_configuration_is_immutable_and_repr_redacts_api_key() -> None:
    secret = "aegis_sdk_never_show_this"
    config = ClientConfig(api_key=secret)

    with pytest.raises(Exception, match="frozen"):
        config.base_url = "https://changed.example"  # type: ignore[misc]

    assert secret not in repr(config)
    assert secret not in str(config)


def test_retry_policy_uses_bounded_exponential_delays() -> None:
    policy = RetryPolicy()

    assert policy.total_attempts == 3
    assert policy.delay_for_retry(1) == 0.5
    assert policy.delay_for_retry(2) == 1.0
    assert policy.delay_for_retry(5) == 4.0
    assert policy.delay_for_retry(1, retry_after=2.25) == 2.25
