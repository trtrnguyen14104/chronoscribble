import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import ClientSession

from apps.local.contracts import AppError
from apps.local.model_settings import ModelSettings
from apps.local.provider_transport import ProviderTransport, retry_delay
from apps.local.server import serve
from apps.local.vault import system_vault
from provider_fixture import FixtureVault
from test_analysis import consent, provider
from test_local_backend import authenticate


class ProviderBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def test_unsupported_system_fails_closed_without_loading_windows(self):
        with patch("apps.local.vault.os", SimpleNamespace(name="posix")):
            vault = system_vault()
        for operation in (vault.seal, vault.unseal):
            with self.assertRaises(AppError) as error:
                operation("fixture-token")
            self.assertEqual(error.exception.code, "KEY_VAULT_UNAVAILABLE")
            self.assertNotIn("fixture-token", str(error.exception))

    async def test_transport_pool_lifetime_and_rate_limit(self):
        transport = ProviderTransport()
        pool = transport.connection_pools(None)
        await anext(pool)
        pinned, remote = transport.connectors.values()
        self.assertIsNot(pinned, remote)
        await pool.aclose()
        self.assertTrue(pinned.closed and remote.closed)
        self.assertIsNone(transport.connectors)
        failure = AppError(429, "MODEL_RATE_LIMIT", "Rate limited")
        failure.retry_after = 12
        self.assertEqual(retry_delay(failure, 0, 90), 12)
        self.assertIsNone(retry_delay(failure, 2, 90))
        transport.request = AsyncMock(side_effect=failure)
        models = ModelSettings(SimpleNamespace(store=None), transport=transport)
        with self.assertRaises(AppError) as error:
            await models.provider_request("http://localhost", {}, timeout=7, loopback=True)
        self.assertIs(error.exception, failure)
        transport.request.assert_awaited_once_with("http://localhost", {}, None, timeout=7, loopback=True)

    async def test_explicit_vault_is_used_for_both_model_credentials(self):
        from aiohttp import web

        async def classify(request):
            self.assertEqual(request.headers["Authorization"], "Bearer classifier-token")
            return web.json_response({"answers": {"check": {"noul": 1}}})

        vault = FixtureVault()
        with tempfile.TemporaryDirectory() as root:
            async with provider(None, classify=classify) as url, serve(root, 0, vault=vault) as app, ClientSession() as client:
                auth = await authenticate(client, app)
                await consent(client, app, auth, url, options={
                    "apiKey": "primary-token", "useJev": True, "jevKey": "classifier-token",
                    "classifierConnection": {"preset": "custom", "baseUrl": url,
                                             "path": "/systemone", "model": "fixture-jev"}})
                row = app.models.config()
                self.assertEqual(vault.unseal(row["api_key"]), "primary-token")
                self.assertEqual(vault.unseal(row["jev_key"]), "classifier-token")
                self.assertNotIn("token", row["api_key"] + row["jev_key"])
