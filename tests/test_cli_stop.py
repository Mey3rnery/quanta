import os
import socket
import subprocess
import sys
import time

import httpx


def test_server_stops_when_the_app_lets_go(tmp_path):
    """The desktop app on Windows holds the server's input; closing it, or dying, stops the server."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "quanta.cli", "--data-dir", str(tmp_path), "serve", "--port", str(port)], stdin=subprocess.PIPE,
                         env={**os.environ, "QUANTA_STOP_WITH_STDIN": "1"})
    try:
        for _ in range(240):
            try:
                assert httpx.get(f"http://127.0.0.1:{port}/api/health").status_code == 200
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        else:
            raise AssertionError("não abriu")
        p.stdin.close()
        p.wait(20)
    finally:
        p.kill()
