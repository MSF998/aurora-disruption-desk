import importlib

from app.tools import airline_api


def test_default_mock_address_skips_localhost_lookup(monkeypatch):
    """On Windows 'localhost' tries IPv6 first and costs about 2 s per call."""
    monkeypatch.delenv("MOCK_API_URL", raising=False)
    spec = importlib.util.find_spec("app.tools.airline_api")
    source = spec.loader.get_source(spec.name)
    assert 'os.getenv("MOCK_API_URL", "http://127.0.0.1:9000")' in source
    assert airline_api.SSL_CONTEXT is not None  # built once, not on every call
