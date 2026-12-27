"""Use real DPAPI on Windows and process-local test credentials elsewhere."""

import os
import secrets

from apps.local.server import serve as serve_local


class FixtureVault:
    def __init__(self):
        self.values = {}

    def seal(self, value):
        handle = secrets.token_hex(16)
        self.values[handle] = value
        return handle

    def unseal(self, handle):
        return self.values[handle]


def serve(*args, **kwargs):
    if os.name != "nt":
        kwargs.setdefault("vault", FixtureVault())
    return serve_local(*args, **kwargs)
