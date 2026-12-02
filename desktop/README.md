# Packaged desktop integration

`usr/share/arch-niri-dux/niri` contains the upstream Dux Niri integration,
vendored verbatim from the dux-shell release matching the pinned dux-shell.
`make lock` refreshes these files with the archive date. The upstream license
is included. No personal dotfiles are used.

The `arch-niri-dux` package owns shared system configuration. The installer
applies vendor presets; new accounts seed from `/etc/skel` via `useradd -m`.
Package upgrades never touch home directories. Changing a service preset
requires an explicit migration for existing systems
([#54](https://github.com/abdulrahman-aj/arch-niri-dux/issues/54)).

## Migrations

User migrations run once per account at graphical login, in file order.
Markers in `~/.local/state/arch-niri-dux/migrations/` stop the queue on
failure; `/etc/skel` carries the same markers so fresh accounts never execute.
No production scripts ship today. See [the migrations
skill](../.agents/skills/migrations/SKILL.md).

## Niri configuration

Greetd uses our `/etc/greetd/dux.toml`; Arch keeps its stock `config.toml`.
The home entrypoint (`~/.config/niri/config.kdl`, from `/etc/skel`) loads
package defaults, optional relative `dms/*.kdl` includes, package-owned
`tail.kdl`, then `overrides.kdl` last. Put personal settings in
`~/.config/niri/overrides.kdl`; skel seeds it with comments only.
`dms/binds.kdl` starts empty; later bindings replace earlier ones, so disable
a shortcut with `spawn "true"`. Package defaults add our own binds from
`extra-binds.kdl` after the vendored Dux set, so user files still win. Seeded
layout and input files stay local, so Dux Settings keeps controlling them.

Mod+Alt+Space opens `arch-niri-dux-menu`, a keyboard menu after Omarchy's that
Dux's launcher draws with `dms dmenu`. Its rows open existing Dux panels and
settings pages; Escape steps back a level, and a second press closes it.
The rows live in one table in that script. The `archNiriDuxMenu` launcher
plugin lists the table's runnable rows (`arch-niri-dux-menu --list`, with live
toggle state), so typing a row's name in the launcher (Mod+Space) finds it, or
`>` lists them all, and a new menu row is searchable with no second edit.
New accounts rank these rows after matching apps but above Dux's Settings
and clipboard results (`config.d/00-arch-niri-dux-menu-search.json`).
Existing accounts can enable "Desktop Menu" in Settings › Plugins; their
Settings results stay first.

Mod+Ctrl+E (or Capture › Pick an emoji) runs `arch-niri-dux-emoji`, which
opens the launcher on the emoji plugin with the trigger set in the plugin's
settings (`:e` by default). Enter copies the pick; Shift+Enter pastes it into
the focused window. New accounts enable the plugin and keep emoji out of
ordinary launcher searches. Where the plugin is off, as on accounts made
before it shipped, the chord opens Settings › Plugins to turn on "Emoji &
Unicode Launcher". Where it has no usable trigger, the chord opens the
plugin's settings page to set one, because Dux 2.1.2 can't open a launcher
plugin directly.

`dms-plugins/emojiLauncher` is devnullvoid/dms-emoji-launcher 1.7.4 (commit
`cd7bbba`, MIT; see its `LICENSE`) from Dux's plugin registry, vendored so the
ISO ships it offline. It keeps upstream's six runtime files: `catalog.js`,
`defaultData.js`, `EmojiLauncher.qml`, `EmojiLauncherSettings.qml`,
`plugin.json` and `LICENSE`. Upstream has no release tags, so refresh all six
together from one upstream commit and update the version and commit here.
They are verbatim except for two changes, marked `arch-niri-dux` where they
add code:

- "Paste on Select" is gone. It typed with `wtype`, which the desktop doesn't
  ship, and Shift+Enter already pastes through Dux. The settings page drops
  its toggle, and `EmojiLauncher.qml` no longer reads, saves or runs it; a
  saved value stays on disk unused.
- The settings page can turn off `noTrigger`, which Dux checks before the
  trigger. While it is on, the Trigger field reads empty, and typing a
  trigger there turns it off. The page's empty-trigger repair also checks the
  trigger's type.

Left out: data/, scripts/, tests/, README,
AGENTS.md, .github/ and the screenshot. Dux counts the plugin as an installed
system plugin, so its updates come with this package, not the registry.

Upstream's `scripts/generate_catalog.py` builds `catalog.js` from its data/
lists: Terminal Root's emoji names (<https://terminalroot.com/emojis.txt>,
credited upstream), Latin-extended letters and math symbols with their
Unicode character names, and a Nerd Font glyph-name export. `defaultData.js`
is a curated list from upstream's earlier plugin that the catalog merges into.
None of these lists carries a licence notice of its own, and Terminal Root's
list states none.

## Applications and session defaults

Fresh users get Papers (PDF), Loupe (images), Text Editor, Celluloid (video),
Decibels (audio), Chromium, Dux Files (folders, portal dialogs), Snapshot
(camera) and Calculator. Defaults live in `/etc/xdg/mimeapps.list`;
`~/.config/mimeapps.list` is left alone. `EDITOR`/`VISUAL` stay `nvim`.
Pick the terminal in Dux Settings or `~/.config/xdg-terminals.list`
(Alacritty is factory default). `~/.local/bin` is on PATH for login shells,
user services and Niri spawns. New users start on Dux's upstream bloom preset;
existing `session.json` files are never overwritten.

## Dux defaults and updates

`/etc/skel` seeds each feature into `~/.config/dms/config.d/00-arch-niri-dux-*.json`.
Change them in Dux Settings, in that file, or in a later-sorting `config.d`
file; `settings.json` loads first and loses. An emptied seed stays so restarts
do not undo an opt-out. Seeds never change an existing value; for existing
accounts add a user migration and update the skel seed.

The update seed puts our release button on the main bar, right of the clock,
visible only when Dux's updater reports a newer arch-niri-dux release.
Clicking opens Dux's updater; Update All runs `pacman -Syu`. Move or remove it
in Dux Settings, Bar. The seeded bar copies Dux 2.1 defaults; re-sync it when
a Dux update changes its default bar.

## Firewall and mDNS

`arch-niri-dux-firewall.service` loads `/usr/share/arch-niri-dux/firewall.nft`
into its own table and drops unsolicited inbound traffic. Avahi runs
resolve-only: printer discovery and `.local` names work, nothing is published.
To open a port (e.g. `sshd`), write to `/etc/arch-niri-dux/firewall.d/sshd.nft`
and run `systemctl reload arch-niri-dux-firewall`. A broken include fails the
reload and keeps the running rules; at boot it fails the unit and leaves only
loopback. Stopping the unit deletes its table and leaves inbound open. Guests
(Docker/libvirt) need an `iifname` rule for their bridge. To use another
firewall, disable the unit; with stock `nftables.service` a packet must pass
both tables.
To publish again, add a later-sorting
`/etc/systemd/system/avahi-daemon.service.d/` drop-in resetting `ExecStart=`
to `/usr/bin/avahi-daemon -s`, then allow inbound UDP 5353.

## System policy

System policy belongs to the integration package: mkinitcpio MODULES and HOOKS,
Limine defaults, the root Snapper config, service presets and recovery
drop-ins. To override mkinitcpio, use a later-sorting
`/etc/mkinitcpio.conf.d/*.conf` drop-in and rebuild the initramfs. Systemd
overrides belong under `/etc/systemd/`. See [package
repositories](../packages/README.md#repositories) for update sources.
The `[omarchy]` section sets `Usage = Install Sync`: `pacman -Syu` upgrades
the pinned boot packages from our repository only, and our first-listed
repository wins those names regardless of version, so explicit installs take
the pinned copies too. Omarchy's repo stays available for explicit installs
of packages we don't carry.
`snap-pac` snapshots around transactions; recovery entries use `noresume`.
Timeline snapshots are disabled; number cleanup keeps 10 regular and
5 important snapshots.

## Boot-policy upgrades

Every `arch-niri-dux` upgrade triggers `95-arch-niri-dux-boot-policy.hook`,
which rebuilds initramfs images and boot entries. The hook excludes first
installation; the installer rebuilds explicitly after machine settings and EFI
deferral.

## NVIDIA

The package ships the NVIDIA policy inert; it takes effect only while a
package providing `NVIDIA-MODULE` is installed. `60-arch-niri-dux-nvidia.hook`
runs `/usr/lib/arch-niri-dux/apply-nvidia` whenever an NVIDIA module or DKMS
source changes. It links `/etc/mkinitcpio.conf.d/nvidia.conf` to the
package's `mkinitcpio-nvidia.conf` and removes that link when no driver
remains; a file or link of your own at that path is left alone. Limine's
mkinitcpio hook then rebuilds the initramfs. The policy loads the four NVIDIA
modules early and drops the `kms` hook only when every display controller is
NVIDIA, so hybrid laptops keep early KMS on the integrated GPU for the unlock
prompt. Both drivers already default to `nvidia_drm` `modeset=1` and
`fbdev=1`, so no modprobe options ship.
`/etc/nvidia/nvidia-application-profiles-rc.d/50-arch-niri-dux-niri.json`
stops Niri from holding about 1 GiB of video memory. Niri needs no session
variables, and the Dux shell picks its own EGL vendor and decoder settings.

To add the driver after installation, install the list for your card and
reboot; the hook does the rest. `-Syu` upgrades the kernel in the same
transaction, so the modules match the kernel that boots:

```sh
# Turing (RTX 20, GTX 16) and newer
sudo pacman -Syu nvidia-open nvidia-utils lib32-nvidia-utils libva-nvidia-driver
# Maxwell, Pascal and Volta (GTX 900, GTX 1000)
sudo pacman -Syu nvidia-580xx-dkms nvidia-580xx-utils lib32-nvidia-580xx-utils linux-headers
```

## Locking

The [Dux defaults](#dux-defaults-and-updates) seeder writes lock choices into
`~/.config/dms/config.d/00-arch-niri-dux-lock.json`: lock before suspend and
on idle after 600 seconds on AC or battery, and outputs power off 60 seconds
after locking on AC or battery. Existing sessions pick them up on
the next DMS start.
