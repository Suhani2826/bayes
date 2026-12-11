// Reports the mouse position to Explainer Buddy over D-Bus, so its cursor can follow yours.
// Wayland doesn't give apps the pointer position; GNOME Shell (and so an extension) knows it.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node>
  <interface name="io.github.ExplainerBuddy.Pointer">
    <method name="GetPosition">
      <arg type="i" direction="out" name="x"/>
      <arg type="i" direction="out" name="y"/>
    </method>
    <signal name="Moved">
      <arg type="i" name="x"/>
      <arg type="i" name="y"/>
    </signal>
  </interface>
</node>`;

export default class ExplainerBuddyPointer extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, '/io/github/ExplainerBuddy/Pointer');
        this._last = [-1, -1];
        // ~30 times a second, only sends something when the mouse actually moved.
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 33, () => {
            const [x, y] = global.get_pointer();
            if (x !== this._last[0] || y !== this._last[1]) {
                this._last = [x, y];
                this._dbus.emit_signal('Moved', new GLib.Variant('(ii)', [x, y]));
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    GetPosition() {
        const [x, y] = global.get_pointer();
        return [x, y];
    }

    disable() {
        if (this._timer) GLib.source_remove(this._timer);
        this._timer = null;
        this._dbus?.unexport();
        this._dbus = null;
    }
}
