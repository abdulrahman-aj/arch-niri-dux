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
    signal itemsChanged

    property var rows: []
    property double listedAt: 0

    Process {
        id: lister
        command: ["arch-niri-dux-menu", "--list"]
        stdout: StdioCollector {
            onStreamFinished: {
                root.rows = text.split("\n").filter(line => line).map(line => {
                    const [menu, label, icon, command, state] = line.split("|");
                    return { menu, label, icon, command, on: state === "on" };
                });
                // Stamped on finish, so the refresh this triggers stays cached.
                root.listedAt = Date.now();
                root.pluginService?.requestLauncherUpdate("archNiriDuxMenu");
            }
        }
    }

    function getItems(query) {
        // Toggles change between launcher opens; Dux asks on every keystroke.
        if (!lister.running && Date.now() - listedAt > 2000)
            lister.running = true;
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
