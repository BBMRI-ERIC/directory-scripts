"""Probe public Directory web links without giving respondents access to the runner's network."""

import ipaddress
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import certifi
import urllib3
from public_endpoint import is_public_unicast


def public_http_status(url: str) -> int:
    """Run one probe in a short-lived worker so even DNS and slow headers are bounded.

    Args:
        url: Untrusted Directory URL, sent on stdin rather than the command line.

    Returns:
        The final HTTP status without downloading a response body.

    Raises:
        ValueError: Destination policy rejected the URL or a redirect.
        TimeoutError: The entire probe exceeded twenty seconds.
        OSError: Transport, DNS, TLS or worker failure.
    """
    if not isinstance(url, str) or len(url.encode("utf-8")) > 8192:
        raise ValueError("Invalid web address")
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                                input=url.encode("utf-8"), stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=20, check=False)
    except subprocess.TimeoutExpired:
        raise TimeoutError("Public web probe timed out") from None
    if result.returncode == 2:
        raise ValueError("Not a permitted public web address or redirect")
    if result.returncode or not result.stdout.strip().isdigit():
        raise OSError("Public web probe failed")
    return int(result.stdout)


def _probe_headers(url: str) -> int:
    """Fetch only HTTP status/redirect headers using validated destination IPs.

    Args:
        url: Untrusted Directory URL. Each redirect must independently qualify as
            a public HTTP(S) URL on the scheme's standard port.

    Returns:
        Final HTTP response status, without downloading the response body.

    Raises:
        ValueError: Invalid destination, non-public address or excessive redirects.
        OSError: Name lookup failed.
        urllib3.exceptions.HTTPError: TLS, transport or HTTP protocol failure.
    """
    for _ in range(6):
        if not url or len(url) > 8192 or "\\" in url or any(ord(c) < 32 or ord(c) == 127 for c in url):
            raise ValueError("Invalid web address")
        parsed = urlsplit(url)
        default = {"http": 80, "https": 443}.get(parsed.scheme)
        if (default is None or not parsed.hostname or parsed.username is not None
                or parsed.port not in (None, default) or "%" in parsed.hostname):
            raise ValueError("Expected a public HTTP(S) address on its standard port")
        host = parsed.hostname.encode("idna").decode("ascii")
        addresses = [ipaddress.ip_address(record[4][0]) for record in
                     socket.getaddrinfo(host, default, type=socket.SOCK_STREAM)]
        if not addresses or not all(map(is_public_unicast, addresses)):
            raise ValueError("Destination is not a public unicast web server")
        target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
        for address in dict.fromkeys(map(str, addresses)):
            pool = (urllib3.HTTPSConnectionPool(address, port=default, server_hostname=host,
                                                assert_hostname=host, cert_reqs="CERT_REQUIRED",
                                                ca_certs=certifi.where()) if parsed.scheme == "https"
                    else urllib3.HTTPConnectionPool(address, port=default))
            try:
                with pool as connection:
                    response = connection.urlopen("GET", target, headers={"Host": f"[{host}]" if ":" in host else host},
                                                  retries=False, redirect=False, preload_content=False,
                                                  timeout=urllib3.Timeout(connect=5, read=10))
                    try:
                        location = response.headers.get("Location")
                        if response.status not in {301, 302, 303, 307, 308} or not location:
                            return response.status
                        url = urljoin(url, location)
                    finally:
                        response.close()
                break
            except (OSError, urllib3.exceptions.HTTPError):
                continue
        else:
            raise OSError("No reachable public address")
    raise ValueError("Too many redirects")


if __name__ == "__main__":
    try:
        print(_probe_headers(sys.stdin.buffer.read(8193).decode("utf-8")))
    except ValueError:
        sys.exit(2)
    except (OSError, urllib3.exceptions.HTTPError):
        sys.exit(1)
