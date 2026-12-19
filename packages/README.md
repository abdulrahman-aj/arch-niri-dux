# Package inputs

`tools.packages.artifacts` verifies and fetches release artifacts using the pinned public key.
`tools.release.repository` owns signing, publication and release history selection.
The builder uses the artifact consumer; publication remains behind `tools/release/publish.sh`.

[`integration/PKGBUILD`](integration/PKGBUILD) builds two packages.
`arch-niri-dux` installs the desktop configuration and scripts. The
`arch-niri-dux-baseline` metapackage requires the packages listed in
`packages.target`. Removing it lets you remove optional apps while keeping
integration updates.

`tools/packages/integration.py` prepares a deterministic local source archive and
records its checksum for makepkg. Release ISOs fetch the exact signed release
artifacts. Development ISOs build the local recipe. The installer installs the
packages, and pacman tracks their files.

## Repositories

`packages/archive-date` pins every Arch binary package in the offline ISO
payload to one Arch Linux Archive snapshot
(`https://archive.archlinux.org/repos/YYYY/MM/DD`), and
`packages/omarchy-pin.json` pins the reviewed Omarchy packages by hash and
signature: the boot hooks (`limine-mkinitcpio-hook`, `limine-snapper-sync`)
and the NVIDIA 580xx driver (`nvidia-580xx-dkms`, `nvidia-580xx-utils`,
`lib32-nvidia-580xx-utils`) for Maxwell, Pascal and Volta cards, which Arch
no longer packages. The installed repository order is arch-niri-dux at
`https://abdulrahman-aj.github.io/arch-niri-dux/x86_64`, then core, extra and
multilib, then omarchy.
Our repository comes first so another repository cannot shadow our packages.
It also carries the exact pinned Omarchy packages, signed with our
release key, so installed machines take only the versions a release verified.
multilib holds the 32-bit NVIDIA libraries; enabling it everywhere keeps
`lib32-nvidia-utils` updating with `nvidia-utils`.
The installed `[omarchy]` section sets `Usage = Install Sync`, so `pacman
-Syu` never upgrades from Omarchy. Our repository is listed first and wins by
name regardless of version, so explicit installs of the pinned packages
take our pinned copies too; Omarchy's repo stays usable for explicit installs
of anything else.
The date freezes the build payload only: installed systems track the rolling
mirrors in `/etc/pacman.d/arch-niri-dux.conf`, so `pacman -Syu` keeps updating
Arch packages after installation. The integration repository
retains `Required TrustedOnly`; other repositories inherit `Required
DatabaseOptional`.

Run `make lock` to refresh the archive date, the Omarchy pin, and the vendored
Dux files. It picks the latest available archive snapshot, vendors the Niri
configuration from the dux-shell release matching that snapshot's dux-shell,
and rewrites the pins; the Omarchy pin records each package's dependencies, so
builds never read Omarchy's database. The build guest resolves the requested
package lists against the pinned date, downloads them with pacman, and checks
every signature against `keys/trusted-packagers.gpg`; the manifest records what
was downloaded. Builds reuse the shared verified download cache.

## Dux app builds

`dux-apps/` contains reviewed recipes for Dux Greeter, Search, Calendar and Files,
and for `dux-qt-runtime`, the shared QML runtime that Greeter, Calendar and Files
load as `libdux-qt-runtime.so.0`. Their upstream binaries do not embed it, and Arch
packages it only in the AUR, so we ship the upstream prebuilt library like the apps.
Upstream builds each runtime release against one Qt version and names that version
in the asset; the recipe does not pin Qt, because a pin would block `pacman -Syu` on
every Arch Qt update. The runtime uses private Qt APIs, so after Arch moves to a new
Qt minor release, ship the runtime upstream built for it.
`dux-apps-recipes.json` pins every recipe file's hash, and builds refuse changed
files. `tools/packages/dux_apps.py` builds them as an unprivileged user, and
`makepkg` verifies every upstream source checksum. The build guest first places
those sources in the shared verified download cache, keyed by checksum and
retried on failure, so a warm cache builds without GitHub, which sometimes
refuses release-asset downloads with HTTP 618. Integration releases sign and
publish them in our repository, like our own packages. Installed systems never
use the AUR.

The scheduled `dux-apps.yml` workflow tracks upstream GitHub releases rather
than the AUR, so updates do not wait for or trust it. When Dux tags a
release, `tools/packages/update_dux_apps.py` updates `pkgver`, `pkgrel`, checksums,
recipe hashes, `source_date_epoch`, the runtime's Qt version and the vendored upstream trust files.
Policy, service, desktop, portal and greeter configuration files are local
sources next to their recipes, so upstream changes appear as readable PR diffs. Release-asset checksums must equal
GitHub's published digests. Repository files at the release tag have no
published digest. The workflow opens a PR and never merges or publishes.

## ISO inventory

Every `packages/packages.*` list is on the ISO. `packages.target` is what
every install gets, and the baseline metapackage requires it. Hardware lists,
`packages.nvidia` (Turing and newer) and `packages.nvidia-580xx`, are added
only on machines that need them, so they stay out of the metapackage.

`tools/build/payload.py` finalizes the ISO repository, checksums and combined
`out/packages.manifest.json` after the package producers finish. It rejects
missing, unexpected or mismatched packages and checks the generated database
against their declared inventory.

The manifest records the pinned archive date, the downloaded Arch packages, and
our packages with their hashes and recipe provenance. Dux's system updater or
`pacman -Syu` updates everything from signed repositories. `base-devel` provides `sudo`, which the installer
configures for `wheel`, and `fakeroot`, which Dux's updater uses to check for
updates without root.

See [boot-policy upgrades](../desktop/README.md#boot-policy-upgrades) for
package transaction hooks and first-install ordering.
