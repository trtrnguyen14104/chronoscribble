"""Bounded provider HTTP requests with isolated headers and pooled connections."""
import json
import socket
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from aiohttp import ClientError, ClientSession, ClientTimeout, TCPConnector
from aiohttp.abc import AbstractResolver
from yarl import URL

from .contracts import AppError, require


TRANSPORT_CODES = {"MODEL_TIMEOUT", "MODEL_NETWORK_ERROR", "MODEL_PROVIDER_BUSY",
                   "MODEL_UNAVAILABLE", "MODEL_RATE_LIMIT", "MODEL_LOCAL_OFFLINE"}


def retry_delay(error, retries, timeout):
    if error.code not in TRANSPORT_CODES or retries >= 2:
        return None
    delay = max(2 ** (retries + 1), getattr(error, "retry_after", 0))
    return delay if delay <= max(30, timeout) else None


class LocalhostResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": socket.AF_INET,
                 "proto": 0, "flags": socket.AI_NUMERICHOST}]

    async def close(self):
        pass


class ProviderTransport:
    def __init__(self):
        self.connectors = None

    async def connection_pools(self, _app):
        self.connectors = {True: TCPConnector(resolver=LocalhostResolver()), False: TCPConnector()}
        try:
            yield
        finally:
            for connector in self.connectors.values():
                await connector.close()
            self.connectors = None

    async def request(self, url, headers, body=None, *, timeout=90, loopback=False):
        try:
            pinned = loopback and URL(url).host == "localhost"
            if self.connectors is None:
                connector = TCPConnector(resolver=LocalhostResolver()) if pinned else None
            else:
                connector = self.connectors[pinned]
            # Pool only transports. Headers, cookies and timeouts are request-local.
            async with ClientSession(timeout=ClientTimeout(total=timeout), connector=connector,
                                     connector_owner=self.connectors is None) as client:
                method = "POST" if body is not None else "GET"
                async with client.request(method, url, headers=headers, json=body, allow_redirects=False) as response:
                    status = response.status
                    if status < 200 or status >= 300:
                        if 300 <= status < 400:
                            raise AppError(422, "MODEL_ENDPOINT_INVALID", "The base URL redirected. Enter the final API base URL.")
                        if status in (401, 403):
                            raise AppError(422, "MODEL_KEY_REJECTED", "The provider denied access. Check the API key and project permissions.")
                        if status == 404:
                            raise AppError(422, "MODEL_NOT_FOUND", "The provider could not find this model or grant this project access.")
                        if status == 402:
                            raise AppError(429, "MODEL_QUOTA", "The provider quota was reached.")
                        if status == 429:
                            try:
                                data = json.loads(await response.content.read(8192))
                            except (ValueError, RecursionError):
                                data = None
                            details = data.get("error") if isinstance(data, dict) else None
                            if isinstance(details, dict) and details.get("code") in (
                                    "insufficient_quota", "quota_exceeded", "billing_hard_limit_reached"):
                                raise AppError(429, "MODEL_QUOTA", "The provider quota was reached.")
                            error = AppError(429, "MODEL_RATE_LIMIT", "The provider is temporarily rate limited.")
                            retry_after = response.headers.get("Retry-After", "")
                            if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 9:
                                error.retry_after = int(retry_after)
                            elif retry_after:
                                try:
                                    retry_time = parsedate_to_datetime(retry_after)
                                    if retry_time.tzinfo:
                                        error.retry_after = max(0, (retry_time - datetime.now(timezone.utc)).total_seconds())
                                except (OverflowError, TypeError, ValueError):
                                    pass
                            raise error
                        if status in (503, 529):
                            raise AppError(503, "MODEL_PROVIDER_BUSY", "The provider is temporarily overloaded or unavailable.")
                        if status >= 500:
                            raise AppError(502, "MODEL_UNAVAILABLE", "The provider returned a server error. Try again later.")
                        raise AppError(422, "MODEL_REQUEST_REJECTED", "The provider rejected the request.")
                    data = bytearray()
                    async for part in response.content.iter_chunked(65536):
                        require(len(data) + len(part) <= 2_000_000, 502, "MODEL_OUTPUT_INVALID",
                                "The provider response was too large.")
                        data.extend(part)
                    return json.loads(data)
        except TimeoutError:
            raise AppError(504, "MODEL_TIMEOUT", "The connection to the provider timed out.") from None
        except (ValueError, RecursionError):
            raise AppError(502, "MODEL_OUTPUT_INVALID", "The provider returned invalid JSON.") from None
        except ClientError:
            if loopback:
                raise AppError(502, "MODEL_LOCAL_OFFLINE", "The local server is not accepting the connection.") from None
            raise AppError(502, "MODEL_NETWORK_ERROR", "Chronoscribble could not reach the provider.") from None
