// ide-turn-alerts helper: answers one question over the session bus, "is a code editor in front?".
// GNOME closes its own window list to other programs, so the plugin's hook asks this extension instead.
// It answers only with an editor name (code, code-insiders, cursor, antigravity) or "", never with
// other apps or window titles. Called as:
//   gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell/Extensions/IdeTurnAlerts \
//     --method org.gnome.Shell.Extensions.IdeTurnAlerts.FrontEditor
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const PATH = '/org/gnome/Shell/Extensions/IdeTurnAlerts';
const IFACE = `<node>
  <interface name="org.gnome.Shell.Extensions.IdeTurnAlerts">
    <method name="FrontEditor"><arg type="s" direction="out" name="editor"/></method>
  </interface>
</node>`;
// The editor's name for the hook -> the app ids and window classes it has: .deb/.rpm (old and new
// desktop file names), Snap, Flatpak, and the window class, lowercased and without ".desktop".
const EDITORS = {
    'code': ['code', 'code-url-handler', 'com.microsoft.vscode', 'com.microsoft.vscode.urlhandler',
        'code_code', 'com.visualstudio.code', 'visual-studio-code'],
    'code-insiders': ['code-insiders', 'code-insiders-url-handler', 'com.microsoft.vscodeinsiders',
        'com.microsoft.vscodeinsiders.urlhandler', 'code-insiders_code-insiders', 'com.visualstudio.code.insiders'],
    'cursor': ['cursor', 'cursor-url-handler', 'co.anysphere.cursor', 'cursor_cursor', 'grokbuild', 'grok-build'],
    'antigravity': ['antigravity', 'antigravity-url-handler', 'com.google.antigravity', 'com.google.antigravity-ide',
        'antigravity-ide', 'antigravity-ide-url-handler', 'antigravity-ide-snap_antigravity-ide'],
};

// "Code - Insiders" -> "code-insiders", "com.microsoft.VSCodeInsiders.desktop" -> "com.microsoft.vscodeinsiders"
function norm(name) {
    return (name || '').toLowerCase().replace(/\.desktop$/, '').replace(/\s+-\s+/g, '-').replace(/\s+/g, '-');
}

class FrontEditor {
    FrontEditor() {
        if (Main.sessionMode.isLocked)
            return '';
        const win = global.display.focus_window;
        if (!win)
            return '';
        const app = Shell.WindowTracker.get_default().get_window_app(win);
        for (const name of [app ? app.get_id() : '', win.get_wm_class(), win.get_wm_class_instance()]) {
            const n = norm(name);
            for (const [editor, ids] of Object.entries(EDITORS)) {
                if (ids.includes(n))
                    return editor;
            }
        }
        return '';
    }
}

export default class IdeTurnAlertsExtension extends Extension {
    enable() {
        this._object = Gio.DBusExportedObject.wrapJSObject(IFACE, new FrontEditor());
        this._object.export(Gio.DBus.session, PATH);
    }

    disable() {
        this._object?.unexport();
        this._object = null;
    }
}
