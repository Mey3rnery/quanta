"""HTTPS on the local network: the certificate made here and the server answering on both ports."""

import socket
import subprocess
import sys
import time

import httpx
import pytest

from quanta.core.tls import own_certificate


def test_certificate_is_kept_and_renewed_when_the_address_changes(tmp_path):
    cert, key = own_certificate(tmp_path, "192.168.0.16")
    first = cert.read_bytes()
    assert key.stat().st_mode & 0o077 == 0 or sys.platform == "win32"
    assert own_certificate(tmp_path, "192.168.0.16")[0].read_bytes() == first
    assert own_certificate(tmp_path, "192.168.18.5")[0].read_bytes() != first


@pytest.mark.skipif(sys.platform == "win32", reason="stops the server with SIGTERM")
def test_server_answers_in_http_and_https_and_stops(tmp_path):
    ports = []
    for _ in range(2):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
    p = subprocess.Popen([sys.executable, "-m", "quanta.cli", "--data-dir", str(tmp_path), "serve", "--port", str(ports[0]), "--https-port", str(ports[1])],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for url in (f"http://127.0.0.1:{ports[0]}", f"https://127.0.0.1:{ports[1]}"):
            for _ in range(120):
                try:
                    assert httpx.get(url + "/api/health", verify=False, timeout=2).status_code == 200
                    break
                except httpx.TransportError:
                    time.sleep(0.25)
            else:
                pytest.fail(f"{url} não respondeu")
        p.terminate()
        p.wait(15)
    finally:
        p.kill()
