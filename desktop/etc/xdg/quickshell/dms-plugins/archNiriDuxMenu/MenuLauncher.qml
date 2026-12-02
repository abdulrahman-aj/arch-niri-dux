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
    // Toggle marks are live state, so rows are listed again whenever the query
    // changes (each keystroke, and each launcher open), after a row ran, and
    // once a listing is half a second old. The refresh a finished listing
    // requests asks with the same query within Dux's 16 ms plugin-phase timer
    // (Controller.qml), so it is served from the rows and listing can't loop.
    property var listedFor: null
    property double listedAt: 0
    property var listingFor: null
    property var wanted: null

    // One listing runs at a time; the latest query waits for it.
    function list(query) {
        wanted = query;
        if (lister.running)
            return;
        listingFor = query;
        lister.running = true;
    }

    Process {
        id: lister
        command: ["arch-niri-dux-menu", "--list"]
        onRunningChanged: {
            if (!running && root.wanted !== root.listingFor)
                root.list(root.wanted);
        }
        stdout: StdioCollector {
            onStreamFinished: {
                root.rows = text.split("\n").filter(line => line).map(line => {
                    const [menu, label, icon, command, state] = line.split("|");
                    return { menu, label, icon, command, on: state === "on" };
                });
                root.listedFor = root.listingFor;
                root.listedAt = Date.now();
                root.pluginService?.requestLauncherUpdate("archNiriDuxMenu");
            }
        }
    }

    function getItems(query) {
        // The age check covers reopening on the same query, for example from
        // launcher history, after a toggle changed elsewhere.
        if (query !== listedFor || Date.now() - listedAt > 500)
            list(query);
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
        // A listing still running may predate this action, so drop it too.
        listedFor = listingFor = null;
        Quickshell.execDetached(["bash", "-c", item.action]);
    }
}
