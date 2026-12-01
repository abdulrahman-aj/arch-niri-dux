# Install guide

This guide takes you from download to desktop. Check the [requirements](README.md#requirements) first. Back up
anything you care about: choosing Erase in the installer deletes everything on the selected disk.

<!-- TODO(maintainer): at the next release, bump the version, file names and key link below and drop this note. -->
This guide describes the installer in the next release, which isn't published yet. Release 0.3.2, the latest
published one, has an older installer whose screens differ from steps 5 to 7.

## 1. Download

<!-- TODO(maintainer): replace with the ISO download link once hosting is decided. -->
**Download link: not published yet.** Download these three files from the release page and keep them in one folder:

- `arch-niri-dux-0.3.2-x86_64.iso`, the installer
- `SHA256SUMS`, the file's checksum
- `SHA256SUMS.sig`, the project's signature over that checksum

Then download the project's public key from this repository, not from the download page:
[`integration-signing.gpg`](https://raw.githubusercontent.com/abdulrahman-aj/arch-niri-dux/v0.3.2-1/keys/integration-signing.gpg).
Save it as `integration-signing.gpg` in the same folder. A key that comes from the same place as the ISO proves
nothing, because whoever could change the ISO could change that key too.

## 2. Check the download

These commands confirm that the project signed the ISO and that your copy is complete. They need Linux with GnuPG
and GNU coreutils; on Windows, run them in WSL. Run them in the folder with the four files:

```sh
echo 'd296f2efe406b0172b0006fb98e9e515ef1e9cf69dc63e6d6694cf572886fe0f  integration-signing.gpg' |
  sha256sum --check --strict &&
gpgv --keyring ./integration-signing.gpg SHA256SUMS.sig SHA256SUMS &&
sha256sum --check --strict SHA256SUMS
```

Continue only if all three succeed. The output should include `integration-signing.gpg: OK`, a good signature
from `gpgv`, and `arch-niri-dux-0.3.2-x86_64.iso: OK`.

The first command checks that the key you downloaded is exactly the key named here. The second checks that the
project signed `SHA256SUMS`. The third checks your ISO against it.

An older release also has a valid signature, so make sure the file name names the release you meant. Copy the
commands from this page as it is now, not from a saved copy: if the project ever replaces its key, this page names
the new one.

## 3. Write the USB stick

Writing the ISO erases the USB stick. Use a stick of at least 8 GB.

- On Linux, GNOME Disks can do it: select the stick, open the menu, choose Restore Disk Image and pick the ISO. Or
  run `sudo dd if=arch-niri-dux-0.3.2-x86_64.iso of=/dev/sdX bs=4M status=progress oflag=sync`, with `/dev/sdX`
  replaced by the stick. `lsblk` lists your disks. Picking the wrong one erases it.
- On Windows, use [Rufus](https://rufus.ie). When it asks, choose DD image mode.
- On macOS or Windows, [balenaEtcher](https://etcher.balena.io) also works.

## 4. Prepare the computer

1. If you want to keep Windows, turn off BitLocker or device encryption in Windows and wait for decryption to
   finish. Do this before changing Secure Boot, or Windows may ask for its BitLocker recovery key. The installer
   refuses to install next to an encrypted Windows partition.
2. Turn off Secure Boot in the firmware settings (often called BIOS or UEFI setup). The installer refuses to run
   while it is on.
3. To keep an existing system, make free space for arch-niri-dux before you start. The installer only uses space
   that is already unallocated; it never shrinks or moves partitions. Leave at least 32 GiB in one piece on the
   disk that holds your existing system, more for automatic swap (see [requirements](README.md#requirements)).
   In Windows, open Disk Management, right-click your main partition and choose Shrink Volume. On Linux, use
   GParted from a live USB.

## 5. Start the installer

Plug in the USB stick and start the computer from it. Most computers show a boot device menu when you press a key
during startup, often F12, F11, F8 or Esc. Choose the entry for the USB stick in UEFI mode.

The USB stick's boot menu waits one second, then the installer starts. Press any key to stay in the menu.

The installer runs in a text screen. Use the arrow keys and Enter to pick options, and type to filter long lists.
Esc cancels at any point before the final confirmation. Nothing is written to disk until you confirm.

## 6. Answer the installer's questions

1. **Disk.** The installer lists disks of at least 32 GiB and what is on each. It never lists the USB stick.
2. **How to use the disk.**

   ![The installer asks how to use the disk](docs/screenshots/installer-storage.png)

   - Erase disk deletes everything on it and installs arch-niri-dux alone.
   - Alongside keeps every existing partition and installs into unallocated space. You pick the free region and
     the existing system to keep in the boot menu. If the disk has no usable free space, the installer says why
     and you can go back. Alongside needs a GPT disk; it refuses BitLocker and Windows dynamic disks.
     [ALONGSIDE.md](ALONGSIDE.md) has the technical details.
3. **Keyboard layout and time zone.** Type to search. The defaults are `us` and Asia/Amman, so pick yours.
4. **Your account.** A username and a computer name.
5. **Swap and hibernation.** Automatic swap is RAM plus 2 GiB and lets the computer hibernate. You can also choose a
   custom size or no swap.
6. **Graphics driver.** This question appears only on computers with a supported NVIDIA card. See
   [NVIDIA graphics](#nvidia-graphics).
7. **Passwords.** The disk passphrase unlocks the encrypted disk at every start. The login password is for your
   account and for `sudo`. Each needs at least 8 characters. Don't lose the disk passphrase: without it, nobody can
   read the disk, including you.
8. **Review.** The installer shows every choice and what it will change on the disk. The confirmation defaults to
   Cancel. Choose Erase and install, or Create partitions and install, to start.

   ![The installer's review screen](docs/screenshots/installer.png)

Installation takes a few minutes. The installer writes its full output to `/var/log/arch-niri-install.log` on the
live system. If something goes wrong, press Alt+F2 for a root shell. Run `tail -50 /var/log/arch-niri-install.log`
to see the end of it, or plug in a second USB stick, mount it (`mount /dev/sdX1 /mnt`) and copy the log there.

When the installer says it is done, remove the USB stick and press Enter to restart.

## 7. First start

1. The boot menu appears. Its default entry starts arch-niri-dux. It also lists a snapshot named "Fresh
   installation", and with Alongside, your other system.
2. Type the disk passphrase at the unlock prompt. If you mistype it, try again. Press Esc to see boot messages. If
   graphics don't work, a text prompt asks for the passphrase instead.
3. Log in with your username and login password.
4. Connect to Wi-Fi from the network icon in the bar.

Next, read [first steps](README.md#first-steps) for the keyboard shortcuts.

## NVIDIA graphics

NVIDIA support is experimental and untested on real hardware. Release 0.3.2 has no driver choice and always
installs the open-source Nouveau driver.

When the installer finds an NVIDIA card, it offers NVIDIA's driver (the default) or Nouveau:

- Turing (RTX 20, GTX 16) and newer cards get `nvidia-open`.
- Maxwell, Pascal and Volta cards (GTX 900, GTX 1000) get the 580xx driver. Its kernel module builds during
  installation, which takes longer.
- Kepler and older cards keep Nouveau. NVIDIA's legacy driver for them isn't packaged for current kernels.

If the NVIDIA driver fails, reinstall and pick Nouveau. To add the driver to a system that has Nouveau, see
[NVIDIA](desktop/README.md#nvidia).

## Try it in a virtual machine first

You can install into a virtual machine before touching a real disk. Give it UEFI firmware, a virtual disk of at
least 32 GiB and 3D acceleration (virtio-gpu with virgl). The project's own tests use QEMU this way, with 8 GiB of
memory; VirtualBox and VMware are untested. Choose Erase for the virtual disk only.
