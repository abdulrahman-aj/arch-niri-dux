# Building and testing

Building requires Linux, Nix and Make. A first build needs about 15 GiB free: up to 8 GiB for the builder
disk (kept for later builds), 3.5 GiB of downloaded packages shared by every checkout, and 3 GiB for the
ISO. Agents' builds and VMs require 30 GiB free, a margin for parallel streams. The builder VM gets 8 GiB
of memory, less when the machine has less available. VM verification also needs KVM.

```sh
make iso
make verify
```

`make iso` builds the ISO from the signed packages of the release in the recipe. To build unreleased
integration changes, run `make iso-development` instead. To test-drive the installer by hand in a window, run `make try` (humans only; agents use `make verify-fast ARGS=--keep`). It shows a picker menu of your VMs, plus entries to create (`New VM`) or remove (`Delete a VM`) one. Creating a VM prompts for a name, what to install (the latest release or this checkout), RAM in GiB, and disk in GiB; the answers are stored with the VM and reused on every open, so nothing is asked again. Each VM keeps its disk under `~/.local/share/arch-niri-dux/try/<name>/` and boots its installed system; while its disk is still blank, its stored install source's ISO is attached so it boots that installer. Release installers are plain `out/*.iso` files built with `make iso`; checkout installers end in `-development.iso` and are built with `make iso-development`, so both kinds coexist in `out/`. A VM whose disk is still blank installs from its ISO, so when that ISO is missing, or is a checkout ISO built from a different commit or different uncommitted changes to tracked files (untracked files never count), `make try` offers to build it with the matching make target (default yes) and names the commit and branch of both the ISO and the checkout. Booting a blank VM names the ISO and, for a checkout ISO, the commit it was built from; once that boot installs, the VM menu and later boot lines show it next to the VM. An installed VM boots its disk alone, without asking about the ISO; to redo an install that never finished, delete the VM and create it again. To reuse a checkout ISO built on another machine, copy it and its `.iso.source` file into `out/` of a checkout at the same commit with no uncommitted changes to tracked files; `make try` prefers the ISO that matches the checkout over newer-dated ones. Builds show their stages and progress on screen and write their full output to `out/try-build.log`. `New VM` checks free disk space before asking anything, and a build warns when memory is tight. Release ISOs are never treated as stale. Arch packages come from the date pinned in
`packages/archive-date`; run `make lock` to move it forward. The build writes the ISO and its checksums to
`out/`. An ISO stays installable only while its install keyring's earliest signing key is still valid;
the installer refuses before touching the disk once a key has expired, so replace distributed ISOs before then. [Verification](VERIFICATION.md) lists the test targets, VM requirements and current limits, and
[release maintenance](packages/RELEASING.md) covers publishing.

Each checkout gets its own build state in `~/.cache/arch-niri-dux-build-<checkout-path-hash>` (under
`$XDG_CACHE_HOME` when set). Set `BUILD_STATE=/path/with/space` to use another directory. You manage an
explicit `BUILD_STATE` yourself, and `make gc` leaves it alone. All build states share one cache of verified
downloads in `$XDG_CACHE_HOME/arch-niri-dux-downloads` (default `~/.cache`). Builds recheck each file's hash
or signature before using it. The cache never deletes old versions, and deleting the whole cache is safe.

Signed binary packages and reviewed Dux app recipes have separate pins. See [package
inputs](packages/README.md) and [desktop configuration](desktop/README.md#niri-configuration). Rebuilding
our packages from the same pinned inputs does not produce byte-identical packages.
