"""Select the credential backend without loading Windows APIs on other systems."""

import os
from typing import Protocol

from .contracts import AppError


class CredentialVault(Protocol):
    def seal(self, value: str) -> str: ...
    def unseal(self, value: str) -> str: ...


class UnavailableVault:
    def seal(self, value):
        raise AppError(503, "KEY_VAULT_UNAVAILABLE", "No supported credential vault is available.")

    unseal = seal


def system_vault() -> CredentialVault:
    if os.name == "nt":
        from . import vault_windows
        return vault_windows
    return UnavailableVault()


def seal(value):
    return system_vault().seal(value)


def unseal(value):
    return system_vault().unseal(value)
