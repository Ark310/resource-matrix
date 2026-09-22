"""Portal credentials, kept in the Windows Credential Manager.

`keyring` writes to the OS vault — the same store Chrome and Outlook use,
encrypted against the signed-in Windows account. Nothing goes to a file, and
nothing goes anywhere this project can read without Windows unlocking it first.

The username is stored in settings so the sign-in box can be pre-filled; only
the password reaches the vault. That split matters: a settings file that can be
copied off the machine then carries no secret.

Every call tolerates a missing or broken backend. A vault that will not open is
a reason to ask for the password again, never a reason the app fails to start.
"""
from __future__ import annotations

SERVICE = "ContosoResourceMatrix"
USERNAME_KEY = "portal-username"


def _keyring():
    try:
        import keyring

        return keyring
    except Exception:
        return None


def load_username() -> str:
    vault = _keyring()
    if vault is None:
        return ""
    try:
        return vault.get_password(SERVICE, USERNAME_KEY) or ""
    except Exception:
        return ""


def load_password(username: str) -> str:
    """The saved password for this user, or "" when there is not one."""
    vault = _keyring()
    if vault is None or not username:
        return ""
    try:
        return vault.get_password(SERVICE, username) or ""
    except Exception:
        return ""


def save(username: str, password: str) -> bool:
    """Remember the sign-in. Returns False when the vault refused.

    A failure here is reported, not raised: not being able to remember a
    password is an inconvenience, and it must never cost the operator a refresh
    that would otherwise have worked.
    """
    vault = _keyring()
    if vault is None or not username:
        return False
    try:
        vault.set_password(SERVICE, USERNAME_KEY, username)
        vault.set_password(SERVICE, username, password)
        return True
    except Exception:
        return False


def forget(username: str) -> None:
    """Remove the saved sign-in. Silent when there was nothing to remove."""
    vault = _keyring()
    if vault is None:
        return
    for service, key in ((SERVICE, username), (SERVICE, USERNAME_KEY)):
        try:
            vault.delete_password(service, key)
        except Exception:
            pass


def is_remembered(username: str) -> bool:
    return bool(username) and bool(load_password(username))
