#!/usr/bin/python3
"""Silent full-screen screenshot on GNOME/Wayland through xdg-desktop-portal.

The app registers itself as "explainer-buddy" (matching its .desktop file), so the portal can
remember the one-time "allow screenshots" permission. Prints a JSON line:
  {"ok": true, "path": "/tmp/...png"}  or  {"ok": false, "code": 2, "error": "..."}
Runs with the system python3 because it needs PyGObject (python3-gi).

Usage: screenshot.py [--grant]   (--grant stores the permission so no dialog is ever shown)
"""
import json
import os
import shutil
import sys
import tempfile
import time
from urllib.parse import unquote, urlparse

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

APP_ID = "explainer-buddy"
PORTAL = ("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop")


def out(**kw):
    print(json.dumps(kw), flush=True)


def grant(bus):
    """Store "screenshots allowed" for this app in the portal permission store."""
    bus.call_sync("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore",
                  "org.freedesktop.impl.portal.PermissionStore", "SetPermission",
                  GLib.Variant("(sbssas)", ("screenshot", True, "screenshot", APP_ID, ["yes"])),
                  None, Gio.DBusCallFlags.NONE, -1, None)


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    if "--grant" in sys.argv:  # only store the permission (works from any terminal)
        grant(bus)
        return out(ok=True, granted=True)
    try:
        bus.call_sync(*PORTAL, "org.freedesktop.host.portal.Registry", "Register",
                      GLib.Variant("(sa{sv})", (APP_ID, {})), None, Gio.DBusCallFlags.NONE, -1, None)
    except GLib.Error as e:
        if "already" not in str(e).lower():
            return out(ok=False, code=-1, error=f"register failed: {e.message}")
    token = f"eb{os.getpid()}{int(time.time() * 1000) % 100000}"
    sender = bus.get_unique_name()[1:].replace(".", "_")
    handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
    loop, result = GLib.MainLoop(), {}

    def on_response(_c, _s, _p, _i, _sig, params):
        code, res = params.unpack()
        result.update(code=code, uri=res.get("uri"))
        loop.quit()

    bus.signal_subscribe(PORTAL[0], "org.freedesktop.portal.Request", "Response", handle, None,
                         Gio.DBusSignalFlags.NO_MATCH_RULE, on_response)
    bus.call_sync(*PORTAL, "org.freedesktop.portal.Screenshot", "Screenshot",
                  GLib.Variant("(sa{sv})", ("", {"handle_token": GLib.Variant("s", token),
                                                 "interactive": GLib.Variant("b", False)})),
                  None, Gio.DBusCallFlags.NONE, -1, None)
    GLib.timeout_add_seconds(60, loop.quit)
    loop.run()
    if result.get("code") != 0 or not result.get("uri"):
        return out(ok=False, code=result.get("code", -1),
                   error="denied" if result.get("code") == 2 else "cancelled or timed out")
    src = unquote(urlparse(result["uri"]).path)
    # Move it out of ~/Pictures/Screenshots (or wherever GNOME saved it) so we don't clutter the user's photos.
    dst = os.path.join(tempfile.gettempdir(), f"explainer-buddy-shot-{os.getpid()}.png")
    try:
        shutil.move(src, dst)
    except OSError:
        dst = src
    out(ok=True, path=dst)


if __name__ == "__main__":
    main()
