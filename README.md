# arch-niri-dux

A USB installer for a ready-to-use Arch Linux desktop: the [Niri](https://github.com/YaLTeR/niri) window manager with
the [Dux](https://github.com/duxlabs-dev) shell, installed offline onto an encrypted disk, with a snapshot before every
update and releases that are tested before they reach you.

![The desktop in dark mode](docs/screenshots/desktop-dark.png)

## Why not install Niri and Dux on Arch yourself?

You can. This project is the work you would otherwise do by hand, and keep redoing after updates:

- **Offline install.** The USB stick carries every package, so the whole desktop installs without a network.
- **Encrypted by default.** The system lives on an encrypted disk, unlocked at a graphical prompt when the computer
  starts.
- **Undo for updates.** A snapshot is taken before every package change. If an update breaks something, start the
  previous snapshot from the boot menu and restore it. Your home folder isn't rolled back.
- **Tested releases.** Every release candidate runs through a full set of automated checks in a virtual machine
  (boot, login, apps, suspend, updates, snapshot restore). Its packages are signed, and after they're published the
  release ISO is built from them, installed and booted in a virtual machine before it's offered.
- **An update button** next to the clock when a new arch-niri-dux release is out.
- **Dual boot.** The installer can use free space next to Windows or another Linux and keep it in the boot menu.
- **The pieces wired together:**
  - The login screen unlocks your saved passwords (GNOME Keyring), so browsers don't ask for a second password.
  - Files open in sensible apps: Papers for PDFs, Loupe for images, Celluloid for video, Decibels for audio, Chromium
    for links and Dux Files for folders.
  - One light and dark switch that also changes GTK apps, Qt apps and Chromium.
  - Laptop lid handling: closing the lid suspends when undocked and keeps running on an external display when docked.
    The screen locks before suspend and after 10 idle minutes.
  - A firewall that blocks unsolicited incoming connections and still lets printer discovery, `.local` names and
    Tailscale work.

Niri and Dux are used as their authors ship them. This project picks the defaults, connects them to the rest of the
system and keeps installed machines working through updates.

| | |
| --- | --- |
| ![Choosing how to use the disk](docs/screenshots/installer-storage.png) | ![The installer's review screen](docs/screenshots/installer.png) |
| Choosing how to use the disk | The review screen before anything is written |
| ![The unlock prompt](docs/screenshots/unlock.png) | ![Light mode](docs/screenshots/desktop-light.png) |
| Unlocking the disk at startup | Light mode |

## Requirements

- A 64-bit Intel or AMD computer (x86_64) that boots in UEFI mode.
- Secure Boot turned off in the firmware settings. Support for it is tracked in
  [#49](https://github.com/abdulrahman-aj/arch-niri-dux/issues/49).
- A disk of at least 32 GiB. The installer's automatic swap for hibernation needs RAM plus 31 GiB in total, for
  example 47 GiB with 16 GiB of RAM. Choose a smaller swap or no swap to fit a 32 GiB disk.
- A USB stick of at least 8 GB.
- Intel and AMD graphics need no extra setup. NVIDIA cards: see [NVIDIA graphics](INSTALL.md#nvidia-graphics).

## Install

1. Download the ISO and check its signature.
2. Write it to a USB stick.
3. Turn off Secure Boot and start the computer from the USB stick.
4. Answer the installer's questions. A summary of every choice comes before it writes anything to disk.
5. Remove the USB stick, restart, unlock the disk and log in.

The [install guide](INSTALL.md) walks through each step.

## First steps

The Super key is the Windows key on most keyboards. Super+Space opens the launcher, Super+Return a terminal, and
Super+Shift+/ lists every keyboard shortcut. Connect to Wi-Fi from the network icon in the bar.

How to use the desktop itself is covered by its authors: the [Niri wiki](https://github.com/YaLTeR/niri/wiki) for
windows and workspaces, and [Dux](https://github.com/duxlabs-dev) for the bar, launcher and settings.

What's specific to arch-niri-dux:

- Apps come from the Arch repositories. Search with `pacman -Ss <name>` and install with `sudo pacman -S <package>`.
  No Flatpak or AUR helper comes preinstalled; you can add either yourself.
- To change a Niri setting, put it in `~/.config/niri/overrides.kdl`. That file and your Dux settings survive updates.
- If you chose swap during installation, hibernate with `systemctl hibernate`.

## Updates

When a new arch-niri-dux release is out, an update button appears next to the clock:

![The update button next to the clock](docs/screenshots/update-button.png)

Click it, then Update All. This updates Arch's packages as well as ours. Packages you installed yourself that only
Omarchy's repository carries are the exception: update one with `sudo pacman -S <name>`. You can also update
from a terminal at any time with `sudo pacman -Syu`.

arch-niri-dux follows Arch Linux as a rolling release, so packages update continuously instead of in yearly
versions. Every update is signed, and the system takes a snapshot before it changes anything.

If an update fails because of a new Arch packager key, refresh the keyring first:

```sh
sudo pacman -Sy archlinux-keyring && sudo pacman -Su
```

### Undo a bad update

1. Restart. In the boot menu, choose a snapshot from before the update.
2. Log in and run `sudo limine-snapper-restore`.
3. Restart into the normal entry.
4. Run a full update (`sudo pacman -Syu`) before installing anything else. An older snapshot may still trust signing
   keys that were revoked since.

A restore rolls back the system, including `/var/lib` (databases, Docker and Podman, libvirt images, system
Flatpaks), `/root`, `/srv`, `/opt` and `/usr/local`. It keeps `/home`, `/var/log` and the package cache, which live
on their own Btrfs subvolumes.

The restore keeps the system it replaced as a "backup" entry in the boot menu, in case you restored the wrong
snapshot. Snapper's cleanup leaves that backup alone. Delete it with `sudo snapper -c root delete <id>` once you
no longer need it. The [snapshot policy](desktop/README.md#system-policy) covers what else snapshots protect.

<details>
<summary>If the boot menu doesn't appear</summary>

Start the computer from the USB stick, unlock the disk, mount the system and reinstall the boot loader from the
live system's terminal. Replace `/dev/<encrypted-part>` with the encrypted partition and `/dev/<esp-part>` with the
EFI partition; `lsblk` lists them.

```sh
cryptsetup open /dev/<encrypted-part> dux-root
mount -o subvol=@,compress=zstd:1,noatime /dev/mapper/dux-root /mnt
mount /dev/<esp-part> /mnt/boot
arch-chroot /mnt
pacman -S limine limine-mkinitcpio-hook limine-snapper-sync linux
limine-install
limine-mkinitcpio
limine-snapper-sync
exit
reboot
```

`pacman -S` needs a network connection. Reinstalling these packages also rebuilds the boot image and the boot menu.

</details>

## Known limits

- The project is young and has had little testing on physical machines. Each release passes the
  [automated tests](VERIFICATION.md) in a virtual machine first.
- Only x86_64 computers in UEFI mode. Secure Boot must be off
  ([#49](https://github.com/abdulrahman-aj/arch-niri-dux/issues/49)).
- NVIDIA support is experimental and untested on real hardware.
- Discord screen sharing closes right away
  ([#60](https://github.com/abdulrahman-aj/arch-niri-dux/issues/60)). Screen sharing in Chromium works.
- Dual boot needs free space that already exists on the disk that holds your other system's boot files. The
  installer never resizes partitions, and it can't use free space on a second disk
  ([#99](https://github.com/abdulrahman-aj/arch-niri-dux/issues/99)).
- It isn't a general Arch installer. It installs this one desktop with these choices.
- Most packages come straight from Arch. A few boot helpers and the older NVIDIA driver come from
  [Omarchy](https://omarchy.org)'s repository. This project checks and re-signs those copies.

## Get help

Search the [issues](https://github.com/abdulrahman-aj/arch-niri-dux/issues), then
[open a bug report](https://github.com/abdulrahman-aj/arch-niri-dux/issues/new?template=bug.yml). Include your
arch-niri-dux version (`pacman -Q arch-niri-dux`) and your hardware.

## Development

- [BUILDING.md](BUILDING.md): build the ISO and try it in a virtual machine.
- [VERIFICATION.md](VERIFICATION.md): what the automated tests cover, and which checks still need real hardware.
- [packages/RELEASING.md](packages/RELEASING.md): how releases are published and signed.
- [AGENTS.md](AGENTS.md): rules for contributors and coding agents.

Built on [Arch Linux](https://archlinux.org), [Niri](https://github.com/YaLTeR/niri),
[Dux](https://github.com/duxlabs-dev), [Limine](https://limine-bootloader.org) and
[snapper](http://snapper.io).
