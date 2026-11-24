"""Client IP used for rate limiting and audit is validated (audit finding #1)."""

from types import SimpleNamespace

from app.platform.identity.deps import _client_ip


def _req(host):  # type: ignore[no-untyped-def]
    return SimpleNamespace(client=SimpleNamespace(host=host) if host is not None else None)


def test_valid_addresses_are_normalised() -> None:
    assert _client_ip(_req("203.0.113.7")) == "203.0.113.7"  # type: ignore[arg-type]
    assert _client_ip(_req("2001:DB8::1")) == "2001:db8::1"  # type: ignore[arg-type]


def test_forged_or_oversized_values_are_discarded() -> None:
    for bad in ["x" * 300, "1.2.3.4, 5.6.7.8", "not-an-ip", "", None]:
        assert _client_ip(_req(bad)) is None  # type: ignore[arg-type]
