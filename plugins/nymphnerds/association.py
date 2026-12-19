"""Registers NymphHandler.exe for nymphnerds:// links (per user, no admin needed)."""

from __future__ import annotations

import os
import sys

from .links import SCHEME

HANDLER_EXE = "NymphHandler.exe"


def handler_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), HANDLER_EXE)


def mo2_exe_path() -> str:
    # plugins/nymphnerds/ -> MO2 root
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "ModOrganizer.exe")


def _command() -> str:
    return f'"{handler_path()}" "{mo2_exe_path()}" "%1"'


def current_command() -> str:
    if sys.platform != "win32":
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Classes\{SCHEME}\shell\open\command") as key:
            value, _ = winreg.QueryValueEx(key, "")
            return str(value)
    except OSError:
        return ""


def is_associated() -> bool:
    return current_command().lower() == _command().lower()


def associate() -> None:
    if sys.platform != "win32":
        raise OSError("Link association is only supported on Windows.")
    if not os.path.isfile(handler_path()):
        raise FileNotFoundError(f"{HANDLER_EXE} is missing from {os.path.dirname(handler_path())}")
    import winreg
    base = rf"Software\Classes\{SCHEME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Nymph Nerds Mod Manager Download")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\DefaultIcon") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{mo2_exe_path()}",0')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, _command())
