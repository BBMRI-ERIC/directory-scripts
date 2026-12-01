"""Verify destination policy and bounded redirect handling without network I/O."""

import socket
import subprocess
from hashlib import sha256
from unittest.mock import MagicMock, patch

import pytest

from public_url_probe import _probe_headers, public_http_status


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.1.1", "::1", "ff02::1", "::ffff:127.0.0.1"])
def test_nonpublic_dns_answer_never_connects(address):
    """Reject the entire DNS result if it includes a non-public endpoint.

    Args:
        address: Synthetic forbidden address returned alongside a public address.

    Returns:
        None. Neither address is contacted.
    """
    records = [(None, None, None, None, (ip, 443)) for ip in ("8.8.8.8", address)]
    with patch("socket.getaddrinfo", return_value=records), patch("urllib3.HTTPSConnectionPool") as pool:
        with pytest.raises(ValueError):
            _probe_headers("https://example.test/")
        pool.assert_not_called()


def test_public_tls_probe_pins_address_and_rechecks_redirect():
    """Keep TLS identity while pinning the socket and revalidating the next hop.

    Returns:
        None. The second destination is rejected before a second connection.
    """
    response = MagicMock(status=302, headers={"Location": "https://second.test/"})
    answers = [[(socket.AF_INET, 1, 0, "", (ip, 443))] for ip in ("8.8.8.8", "10.0.0.1")]
    with patch("socket.getaddrinfo", side_effect=answers), patch("urllib3.HTTPSConnectionPool") as pool:
        connection = pool.return_value.__enter__.return_value
        connection.urlopen.return_value = response
        with pytest.raises(ValueError):
            _probe_headers("https://example.test/first")
        assert pool.call_count == 1
        assert pool.call_args.args[0] == "8.8.8.8"
        assert pool.call_args.kwargs["server_hostname"] == "example.test"
        assert pool.call_args.kwargs["assert_hostname"] == "example.test"
        assert connection.urlopen.call_args.kwargs["redirect"] is False
        response.close.assert_called_once()


def test_slow_probe_is_bounded():
    """Include DNS and all redirect hops in one killable worker deadline.

    Returns:
        None. The caller receives a timeout without disclosing the URL in argv.
    """
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("probe", 20)) as run:
        with pytest.raises(TimeoutError):
            public_http_status("https://example.test/")
        assert run.call_args.kwargs["timeout"] == 20
        assert "https://example.test/" not in run.call_args.args[0]


def test_retries_next_validated_public_address():
    """One unavailable address must not hide a successful public alternative.

    Returns:
        None. Both validated addresses are tried and the final status is returned.
    """
    answers = [(socket.AF_INET, 1, 0, "", (ip, 80)) for ip in ("8.8.8.8", "8.8.4.4")]
    with patch("socket.getaddrinfo", return_value=answers), patch("urllib3.HTTPConnectionPool") as pool:
        conn = pool.return_value.__enter__.return_value
        conn.urlopen.side_effect = [OSError(), MagicMock(status=204, headers={})]
        assert _probe_headers("http://example.test/") == 204
        assert [call.args[0] for call in pool.call_args_list] == ["8.8.8.8", "8.8.4.4"]


def test_worker_rejects_non_web_input_without_network():
    """Exercise the real parent/worker protocol without a DNS or HTTP request.

    Returns:
        None. Local-only input is rejected rather than sent to a URL handler.
    """
    with pytest.raises(ValueError):
        public_http_status("not a web address")


def test_cached_failure_is_scoped_to_the_current_entity(tmp_path, monkeypatch):
    """Reuse only a time-limited status, not another entity's warning or URL.

    Args:
        tmp_path: Isolated disk cache for this test.
        monkeypatch: Replaces the network probe and plugin cache.

    Returns:
        None. Both callers receive their own warning and no raw URL is cached.
    """
    from diskcache import Cache
    from types import SimpleNamespace
    from checks import CheckURLs
    probe = MagicMock(side_effect=TimeoutError())
    with Cache(tmp_path) as cache:
        monkeypatch.setattr(CheckURLs, "cache", cache)
        monkeypatch.setattr(CheckURLs, "public_http_status", probe)
        for entity in ("first", "second"):
            warning = SimpleNamespace(message=entity)
            assert CheckURLs.testURL("https://example.test/?private=query", warning) == [warning]
            assert warning.message.startswith(entity)
        key, = cache.iterkeys()
        assert "query" not in key and cache.get(key, expire_time=True)[1] is not None
        probe.assert_called_once()


def test_legacy_nonexpiring_failure_is_rechecked(tmp_path, monkeypatch):
    """Recheck a URL even if an earlier checker cached a failure indefinitely.

    Args:
        tmp_path: Isolated disk cache containing the previous format.
        monkeypatch: Installs the cache and a successful offline probe.

    Returns:
        None. The stale result does not trigger a finding or hide recovery.
    """
    from diskcache import Cache
    from types import SimpleNamespace
    from checks import CheckURLs
    url = "https://example.test/"
    probe = MagicMock(return_value=200)
    with Cache(tmp_path) as cache:
        cache.set("public-web-v1:" + sha256(url.encode()).hexdigest(), "old failure")
        monkeypatch.setattr(CheckURLs, "cache", cache)
        monkeypatch.setattr(CheckURLs, "public_http_status", probe)
        assert CheckURLs.testURL(url, SimpleNamespace(message="Biobank URL")) == []
        probe.assert_called_once_with(url)
