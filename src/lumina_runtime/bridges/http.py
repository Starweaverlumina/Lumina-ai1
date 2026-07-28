"""Restricted JSON HTTP helpers for model bridges."""

from __future__ import annotations

import ipaddress
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .base import BridgeError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True, slots=True)
class EndpointPolicy:
    allow_remote: bool = False
    allowed_hosts: tuple[str, ...] = ()
    allow_http_loopback: bool = True

    def validate(self, url: str) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise BridgeError("bridge endpoint must use http or https")
        if not parsed.hostname or parsed.username or parsed.password:
            raise BridgeError("bridge endpoint host is invalid")
        host = parsed.hostname.rstrip(".").lower()
        if self.allowed_hosts and host not in self.allowed_hosts:
            raise BridgeError("bridge endpoint host is not allowlisted")
        addresses = self._resolve(host)
        is_loopback = bool(addresses) and all(address.is_loopback for address in addresses)
        if parsed.scheme == "http" and not (is_loopback and self.allow_http_loopback):
            raise BridgeError("unencrypted remote bridge endpoints are not allowed")
        if not self.allow_remote and not is_loopback:
            raise BridgeError("remote bridge endpoint is disabled")
        if self.allow_remote:
            for address in addresses:
                if (
                    address.is_private
                    or address.is_link_local
                    or address.is_multicast
                    or address.is_unspecified
                    or address.is_reserved
                ) and not address.is_loopback:
                    raise BridgeError("remote endpoint resolved to a restricted address")

    @staticmethod
    def _resolve(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        try:
            return [ipaddress.ip_address(host)]
        except ValueError:
            pass
        try:
            records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise BridgeError(f"bridge endpoint DNS lookup failed: {exc}") from exc
        unique: dict[str, ipaddress.IPv4Address | ipaddress.IPv6Address] = {}
        for record in records:
            raw = record[4][0]
            address = ipaddress.ip_address(raw)
            unique[str(address)] = address
        return list(unique.values())


def request_json(
    *,
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    max_bytes: int = 4_000_000,
    policy: EndpointPolicy,
) -> tuple[dict[str, Any], float]:
    policy.validate(url)
    body = None
    request_headers = {
        "Accept": "application/json",
        "User-Agent": "Lumina-Runtime/0.1",
    }
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request_headers.update(headers or {})
    request = urllib.request.Request(
        url,
        data=body,
        headers=request_headers,
        method=method,
    )
    started = time.perf_counter()
    try:
        opener = urllib.request.build_opener(_NoRedirect())
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise BridgeError("bridge response exceeded the size limit")
            content_type = response.headers.get("Content-Type", "")
            if "json" not in content_type.lower() and raw.strip():
                raise BridgeError("bridge response was not JSON")
    except urllib.error.HTTPError as exc:
        snippet = exc.read(512).decode("utf-8", errors="replace")
        raise BridgeError(f"bridge HTTP {exc.code}: {snippet}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise BridgeError(f"bridge request failed: {exc}") from exc
    latency_ms = (time.perf_counter() - started) * 1000.0
    try:
        return json.loads(raw or b"{}"), latency_ms
    except json.JSONDecodeError as exc:
        raise BridgeError("bridge returned invalid JSON") from exc
