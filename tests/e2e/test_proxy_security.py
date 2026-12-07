"""Explicit opt-in live proxy security checks; no prediction or credentials."""
import http.client
import os
import socket

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("PRED_EPI_BROWSER_TEST") != "1",
    reason="Explicit live local application opt-in required",
)


def request(method, target, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", 8080, timeout=15)
    try:
        connection.request(method, target, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


@pytest.mark.parametrize("target", ["//untrusted.example/x", "http://untrusted.example/x"])
def test_absolute_or_network_target_rejected(target):
    with socket.create_connection(("127.0.0.1", 8080), timeout=15) as connection:
        connection.sendall(f"GET {target} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        response = connection.recv(4096)
    assert response.split(b"\r\n", 1)[0].startswith(b"HTTP/1.1 400")
    assert request("GET", "/health/live")[0] == 200


@pytest.mark.parametrize("target", ["/%ZZ", "/%00", "/..%2f.env", "/%5c..%5c.env"])
def test_encoded_invalid_paths_never_serve_files(target):
    status, headers, body = request("GET", target)
    assert status == 404
    assert b"PRED_EPI_TOKENS" not in body


def test_api_unauthorized_and_security_headers():
    status, headers, body = request("GET", "/api/v1/tools")
    assert status == 401
    normalized = {key.lower(): value for key, value in headers.items()}
    assert normalized["cache-control"] == "no-store"
    assert normalized["x-content-type-options"] == "nosniff"
    assert normalized["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in normalized["content-security-policy"]


def test_oversized_declared_body_rejected_without_upload():
    status, headers, body = request("POST", "/api/v1/uploads", {"Content-Length": str(12 * 1024 * 1024)})
    assert status == 413


def test_static_post_is_not_forwarded():
    assert request("POST", "/index.html")[0] == 405
