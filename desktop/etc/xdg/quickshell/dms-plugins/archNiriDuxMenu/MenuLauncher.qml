import QtQuick
import Quickshell
import Quickshell.Io

// Makes the desktop menu's rows searchable from Dux's launcher. Rows and their
// live on/off state come from `arch-niri-dux-menu --list`, which reads the
// table the menu itself draws, so a new menu row is searchable with no edit
// here. Dux lists these results under any query of two or more characters;
// the ">" trigger lists them alone. New accounts rank them after matching
// apps but above Dux's Settings and clipboard results (launcherPluginOrder in
// config.d).
Item {
    id: root

    property var pluginService: null
    property string trigger: ">"

    property var rows: []
    property string listed: ""
    property bool listAgain: false

    // One listing runs at a time; a request during it lists once more after.
    function list() {
        if (lister.running) {
            listAgain = true;
            return;
        }
        lister.running = true;
    }

    Process {
        id: lister
        command: ["arch-niri-dux-menu", "--list"]
        onRunningChanged: {
            if (!running && root.listAgain) {
                root.listAgain = false;
                root.list();
            }
        }
        stdout: StdioCollector {
            onStreamFinished: {
                // Only a change asks Dux to refresh. The getItems that refresh
                // makes lists once more and finds nothing new, so a refresh
                // can't request another one and listing can't loop.
                if (text === root.listed)
                    return;
                root.listed = text;
                root.rows = text.split("\n").filter(line => line).map(line => {
                    const [menu, label, icon, command, state] = line.split("|");
                    return { menu, label, icon, command, on: state === "on" };
                });
                root.pluginService?.requestLauncherUpdate("archNiriDuxMenu");
            }
        }
    }

    function getItems(query) {
        // Toggles change outside the launcher too, so every request (each
        // keystroke, each launcher open) lists again. This call answers from
        // the last listing; a changed mark arrives as Dux's refresh.
        list();
        const words = query.toLowerCase().split(/\s+/).filter(word => word);
        return rows.filter(row => {
            const text = (row.menu + " " + row.label).toLowerCase();
            return words.every(word => text.includes(word));
        }).map(row => ({
            // Not the name: the check mark would change it, and Dux keeps
            // the selection on a refreshed list by id.
            id: row.menu + "/" + row.label,
            name: row.on ? row.label + "  ✓" : row.label,
            icon: "material:" + row.icon,
            comment: ["Desktop menu", row.menu].filter(part => part).join(" › "),
            action: row.command,
            categories: ["Desktop menu"]
        }));
    }

    function executeItem(item) {
        Quickshell.execDetached(["bash", "-c", item.action]);
    }
}
