"""The only way out. HTTPS to hosts an adapter names in code; no redirects; size limits.

A caller never supplies a host, so a request body cannot turn this into a network proxy
or send a key somewhere new.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

from .contract import Fault, FaultCode

API_LIMIT = 8 * 1024 * 1024


@dataclass
class Response:
    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)  # lower-case names

    def json(self) -> Any:
        try:
            return json.loads(self.body)
        except (ValueError, UnicodeDecodeError):
            raise Fault(FaultCode.BAD_RESPONSE, "The provider sent an answer that is not readable.") from None


class Transport(Protocol):
    simulated: bool

    def send(self, method: str, url: str, *, hosts: tuple[str, ...], headers: dict[str, str] | None = None,
             body: bytes | None = None, timeout: float = 60, limit: int = API_LIMIT) -> Response: ...


def host_allowed(host: str, hosts: tuple[str, ...]) -> bool:
    """Exact names, or ``.example.com`` for any name below example.com."""
    host = host.lower().rstrip(".")
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in hosts)


def check_url(url: str, hosts: tuple[str, ...]) -> None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Fault(FaultCode.BAD_RESPONSE, "The address is not valid.") from None
    host = parts.hostname or ""
    if parts.username or parts.password or not host or not host_allowed(host, hosts):
        raise Fault(FaultCode.BAD_RESPONSE, "Refused: that address is not on this provider's approved list.")
    if parts.scheme == "http" and host in {"127.0.0.1", "localhost", "::1"}:
        return  # a model server on this computer, only when an adapter lists it
    if parts.scheme != "https" or port not in (None, 443):
        raise Fault(FaultCode.BAD_RESPONSE, "Refused: only secure HTTPS addresses are used.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return
    raise Fault(FaultCode.BAD_RESPONSE, "Refused: a bare IP address is not accepted.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class HttpsTransport:
    simulated = False

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect())

    def send(self, method: str, url: str, *, hosts: tuple[str, ...], headers: dict[str, str] | None = None,
             body: bytes | None = None, timeout: float = 60, limit: int = API_LIMIT) -> Response:
        check_url(url, hosts)
        req = urllib.request.Request(url, data=body, method=method,
                                     headers={"User-Agent": "grounded-studio-gateway", **(headers or {})})
        try:
            with self._opener.open(req, timeout=timeout) as raw:
                return self._read(raw, raw.status, limit)
        except urllib.error.HTTPError as exc:
            with exc:
                return self._read(exc, exc.code, limit)
        except urllib.error.URLError as exc:
            # Refused or unresolved means nothing was sent. Anything else may have been received.
            unsent = isinstance(exc.reason, (ConnectionRefusedError, socket.gaierror))
            raise Fault(FaultCode.VENDOR_OUTAGE if unsent else FaultCode.TIMEOUT,
                        "The provider could not be reached." if unsent else "The provider did not answer in time.",
                        retryable=True, ambiguous=not unsent) from None
        except (TimeoutError, OSError, http.client.HTTPException):
            raise Fault(FaultCode.TIMEOUT, "The connection to the provider broke before it answered.",
                        retryable=True, ambiguous=True) from None

    @staticmethod
    def _read(raw: Any, status: int, limit: int) -> Response:
        data = raw.read(limit + 1)
        if len(data) > limit:
            raise Fault(FaultCode.BAD_RESPONSE, "The provider sent more data than allowed.", ambiguous=True)
        return Response(status, data, {k.lower(): v for k, v in raw.headers.items()})


def _retry_after(resp: Response) -> float | None:
    try:
        return max(0.0, min(3600.0, float(resp.headers.get("retry-after", ""))))
    except ValueError:
        return None


def raise_for(resp: Response, label: str, *, submitting: bool = False) -> None:
    """Turn an HTTP status into a Fault. Vendor text is dropped: it can echo prompts or keys."""
    s = resp.status
    if 200 <= s < 300:
        return
    wait = _retry_after(resp)
    table = {
        400: (FaultCode.INVALID_INPUT, f"{label} did not accept these settings."),
        401: (FaultCode.INVALID_CREDENTIAL, f"{label} did not accept the key. Replace it in Settings, Providers."),
        402: (FaultCode.INSUFFICIENT_CREDIT, f"Your {label} account has run out of credit."),
        403: (FaultCode.PERMISSION_DENIED, f"Your {label} key is not allowed to do this."),
        404: (FaultCode.NOT_FOUND, f"{label} does not know this model or job."),
        413: (FaultCode.INVALID_INPUT, f"The files are too large for {label}."),
        422: (FaultCode.INVALID_INPUT, f"{label} did not accept these settings."),
    }
    if s in table:
        code, msg = table[s]
        raise Fault(code, msg, http_status=s)
    if s == 429:
        raise Fault(FaultCode.RATE_LIMITED, f"{label} is limiting how fast you can send work. Try again shortly.",
                    retryable=True, retry_after=wait, http_status=s)
    if s == 503:
        raise Fault(FaultCode.VENDOR_OUTAGE, f"{label} is overloaded. Try again shortly.",
                    retryable=True, retry_after=wait, http_status=s)
    if s >= 500 or s == 408:  # the job may have been taken before the error
        raise Fault(FaultCode.VENDOR_OUTAGE, f"{label} had a problem.", retryable=True,
                    ambiguous=submitting, http_status=s)
    raise Fault(FaultCode.BAD_RESPONSE, f"{label} answered in an unexpected way (HTTP {s}).", http_status=s)
