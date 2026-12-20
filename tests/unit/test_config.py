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

    assert config.endpoint == "https://api.3.aegisagentics.com/v1/sdk/graphql"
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


@pytest.fixture
def clean_endpoint_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AEGIS_CONTROLTOWER_BASE_URL", "AEGIS_CONTROLTOWER_GATEWAY_URL"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.usefixtures("clean_endpoint_environment")
def test_default_api_and_gateway_origins_are_separate() -> None:
    config = ClientConfig(api_key="aegis_sdk_value")
    assert config.base_url == "https://api.3.aegisagentics.com"
    assert config.connector_gateway_endpoint == "https://mcp.3.aegisagentics.com"


@pytest.mark.usefixtures("clean_endpoint_environment")
@pytest.mark.parametrize("source", ["constructor", "environment"])
def test_custom_base_remains_gateway_fallback(source: str, monkeypatch: pytest.MonkeyPatch) -> None:
    values = {"api_key": "aegis_sdk_value"}
    if source == "constructor":
        values["base_url"] = "https://custom.example///"
    else:
        monkeypatch.setenv("AEGIS_CONTROLTOWER_BASE_URL", "https://custom.example///")
    config = ClientConfig(**values)
    assert config.base_url == "https://custom.example"
    assert config.gateway_url == config.base_url


@pytest.mark.usefixtures("clean_endpoint_environment")
def test_gateway_override_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_CONTROLTOWER_BASE_URL", "https://base-env.example")
    monkeypatch.setenv("AEGIS_CONTROLTOWER_GATEWAY_URL", "https://gateway-env.example///")
    config = ClientConfig(api_key="aegis_sdk_value", base_url="https://base.example")
    assert config.gateway_url == "https://gateway-env.example"
    config = ClientConfig(
        api_key="aegis_sdk_value",
        base_url="https://base.example",
        gateway_url=" https://gateway.example/// ",
    )
    assert config.gateway_url == "https://gateway.example"


@pytest.mark.usefixtures("clean_endpoint_environment")
@pytest.mark.parametrize("field", ["base_url", "gateway_url"])
@pytest.mark.parametrize("value", ["", "  ", "relative/path", "ftp://example.com"])
def test_invalid_endpoint_overrides_remain_errors(field: str, value: str) -> None:
    with pytest.raises(ConfigurationError):
        ClientConfig(api_key="aegis_sdk_value", **{field: value})
