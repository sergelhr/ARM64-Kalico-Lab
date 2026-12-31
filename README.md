# ARM64 Kalico Lab

Personal, unofficial experimental integration of **Kalico on ARM64** with MainsailOS and RatOS Configurator.

This repository documents a single owner's hardware and software experiments. It is not an official RatOS release, an official migration path, or a replacement for the upstream RatOS project. It does not represent the RatOS development team's direction or support commitments. The lab is not intended to split the community or compete with upstream development.

## AI-assisted development and limitations

This personal project has been developed with substantial assistance from ChatGPT (OpenAI). Large language models (LLMs) have been used to help generate and modify code, integration scripts, tests and documentation, as well as to investigate compatibility issues. The project owner sets the objectives, runs the builds and performs hands-on commissioning on the reference printer.

AI-generated or AI-assisted code can contain incorrect assumptions, subtle bugs, security vulnerabilities, incomplete error handling and misleading documentation. AI-assisted tests may also reproduce the same mistaken assumptions as the implementation. Passing automated tests is not proof of correctness or hardware safety. The repository has not undergone a comprehensive independent human code review or security audit.

This is experimental software controlling real hardware, including heaters, motors and power-control circuits. Review the source and verify the actual wiring, hardware configuration, firmware and safety protections before use. Do not treat generated configurations or commissioning procedures as universally valid. Only the hardware and specific observations documented in [Tested hardware](#tested-hardware) have been exercised; other machines and untested features may behave differently.

Feedback, independent review and reproducible bug reports are welcome. AI assistance does not imply endorsement or support from any upstream project, and the original projects retain their own authorship and licenses.

## Current status

The initial source snapshot is based on the locally built 11.2 development baseline. The independent lab repository has a new Git history, retains the original license and source attribution, and contains no automatic GitHub Actions build workflows.

- ARM64 base: MainsailOS 3.0.2 (Debian 13 Trixie).
- Firmware host and supported board builds: pinned [Kalico](https://github.com/KalicoCrew/kalico), replacing Klipper in this experimental image.
- Configuration: pinned RatOS Configurator and compatibility adaptations, not a rewrite.
- Includes Mainsail, Moonraker, Beacon integration, KlipperScreen, and local build scripts.
- Network setup, first-boot hotspot, persistent configuration saving and firmware identification are part of the development baseline.
- Unique Beacon Rev H USB discovery was added during import, with offline tests for missing, multiple and incorrect devices. The changed source has not yet been rebuilt or validated on physical hardware.

The original 11.2 image build completed successfully. That image predates the independent-repository cleanup and is not equivalent to a hardware-qualified build of this repository. Long-duration printing, every catalogue board, and other printer configurations remain unqualified.

## Tested hardware

Earlier commissioning observations apply to one custom **Rat Rig V-Core 3.2H Hybrid 400**.

| Component | Test machine |
| --- | --- |
| Host | Raspberry Pi Compute Module 5, 8 GB RAM, AArch64 |
| Mainboard | BIGTREETECH Manta M8P V2.0 (STM32H723) |
| Toolboard | LDO Orbitool O2s (STM32F072), USB |
| Motion | Hybrid CoreXY, four XY and three Z motors, TMC2209 |
| Extruder | Orbiter 2.5 |
| Hotend | Phaetus Rapido 2 UHF, PT1000 |
| Z probe | Beacon Rev H USB, Contact and Proximity |
| Filament sensor | Orbiter Smart Filament Sensor v2 |
| Display | BTT HDMI7 with KlipperScreen |

The earlier commissioning work included firmware identification, cold startup, heater PID regulation, fan/tachometer checks, XY homing and Z movement, Beacon Contact calibration and Proximity readings, Z-tilt and a saved bed mesh. These observations are not a complete print qualification or a test of every feature. The Voron 2.4 350 profile has not been physically qualified.

See [tested hardware, settings and commissioning evidence](release/phase11/TESTED-HARDWARE.md). Machine-specific overrides, relay startup pins, heater and motor settings must not be copied blindly.

## Screenshots — V-Core 3.2H Hybrid 400

Screenshots of the original 11.2 development image running on the owner's Raspberry Pi Compute Module 5.

### Mainsail dashboard

![Mainsail dashboard on the V-Core 3.2H 400](docs/screenshots/vcore-dashboard.webp)

Printer dashboard with the RatOS welcome logo, Configurator navigation, temperatures, motion controls and fan status.

### Kalico on ARM64 — system and update manager

![Mainsail system and update manager showing Kalico on ARM64](docs/screenshots/kalico-system.webp)

Kalico host and MCU versions, Beacon, MainsailOS 3.0.2 and the image-managed Kalico entry in Update Manager.

These screenshots document the running development image, not full print qualification or validation of the post-import USB changes.

## Build your own ARM64 image — Windows 11 / Ubuntu VM

The build runs locally on Linux, using Docker, CustoPiZer and QEMU to customize the original MainsailOS ARM64 image. The resulting image is for a Raspberry Pi / Compute Module, not the Windows PC or the VM. No GitHub Actions or paid CI minutes are needed.

For more detail, see the [complete Windows 11 / Ubuntu VM guide](release/phase11/BUILD-WINDOWS-11.md), [local commissioning guide](release/README.md) and [configuration migration and rollback guide](release/full/MIGRATION11_2.md).

### 1. Create a build VM

| Requirement | Recommended configuration |
| --- | --- |
| Windows host | Windows 11 Pro or Enterprise, x86-64, Hyper-V enabled |
| Linux guest | Ubuntu 24.04 LTS amd64 |
| Virtual CPUs | 6–12, depending on host capacity |
| VM RAM | 8 GiB minimum recommended; 12–16 GiB preferred |
| VM disk | 150 GiB VHDX on SSD; adequate free space on the Windows host |
| Free Linux disk space | At least 35 GiB per build; 50 GiB or more preferred |
| Network | Internet access and SSH |

In Administrator PowerShell, enable Hyper-V if it is not already enabled:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All
```

Restart Windows when prompted. In Hyper-V Manager, create a Generation 2 VM, attach the verified [Ubuntu amd64 ISO](https://ubuntu.com/download), select the Microsoft UEFI Certificate Authority Secure Boot template, connect the Default Switch and install Ubuntu. Enable hardware virtualization in UEFI/BIOS if required. A working Ubuntu build VM can be reused; there is no need to create a new one.

### 2. Connect to Ubuntu from Windows

In the Ubuntu console:

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
hostname -I
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

In Windows PowerShell, replace the example values with the actual Ubuntu username and VM IPv4 address:

```powershell
$VmUser = "builduser"
$VmIP = "172.20.100.10"
ssh "$VmUser@$VmIP"
```

Verify the SSH host fingerprint against the VM console before trusting it. A Hyper-V Default Switch address may change after a reboot.

### 3. Install Docker and ARM64 emulation

Run the following inside Ubuntu. If Docker is already installed and working, retain that installation instead of mixing Docker package sources.

```bash
sudo apt update
sudo apt install -y git curl ca-certificates python3 xz-utils tmux \
  docker.io qemu-user-static binfmt-support
sudo systemctl enable --now docker
sudo update-binfmts --enable qemu-aarch64
cat /proc/sys/fs/binfmt_misc/qemu-aarch64
sudo docker run --rm --platform linux/arm64 ubuntu:24.04 uname -m
sudo modprobe loop
sudo losetup -f
sudo docker pull ghcr.io/octoprint/custopizer:main
```

The ARM64 container must print `aarch64` even on an x86-64 host. Use a dedicated VM without printer or unrelated removable drives attached: CustoPiZer uses privileged Docker access to mount image partitions. The container's `main` tag is mutable; record its resolved digest for reproducibility.

### 4. Clone the source and verify the base image

This repository is public. Read-only cloning does not require a GitHub account or credentials. Authentication is needed only for actions such as pushing changes to a fork.

```bash
git clone https://github.com/sergelhr/ARM64-Kalico-Lab.git
cd ARM64-Kalico-Lab
git rev-parse HEAD

source phase1/overlay/files/versions.env
BASE="$HOME/ARM64-Kalico-Lab-builds/base"
mkdir -p "$BASE"
if [ ! -e "$BASE/input.img.xz" ]; then
  curl -fL --retry 3 "$MAINSAILOS_IMAGE_URL" -o "$BASE/input.img.xz.part" &&
    mv "$BASE/input.img.xz.part" "$BASE/input.img.xz"
fi
printf '%s  %s\n' "$MAINSAILOS_IMAGE_SHA256" "$BASE/input.img.xz" | sha256sum -c -
```

Proceed only if the checksum is `OK`. The [version lockfile](phase1/overlay/files/versions.env) specifies the original MainsailOS archive and checksum. Never use a previously customized lab image as the base.

### 5. Build locally in a persistent terminal

Check available resources first:

```bash
free -h
df -h "$HOME"
sudo docker ps
bash release/validate.sh
tmux new -s arm64-lab
```

The validation command is offline source validation, not an image build. Inside tmux, assuming the source was cloned into your home directory:

```bash
cd ~/ARM64-Kalico-Lab
WORK="$HOME/ARM64-Kalico-Lab-builds/build-$(date +%Y%m%d-%H%M%S)"
echo "Build directory: $WORK"
sudo -v
bash release/build-local.sh --printer vcore \
  "$HOME/ARM64-Kalico-Lab-builds/base/input.img.xz" "$WORK"
```

Choose `--printer voron` if preparing the Voron identity instead (not physically qualified). The profile option selects the initial identity; it does not establish hardware qualification.

The build can take several hours under QEMU. Detach from tmux with **Ctrl+B**, then **D**; reconnect with `tmux attach -t arm64-lab`. To monitor the journal from another SSH session:

```bash
tail -f "$(ls -t ~/ARM64-Kalico-Lab-builds/build-*/build.log | head -1)"
```

On success, the wrapper reports `Build complete: .../output.img` and creates `output.img.sha256`. Use a new empty workspace for each attempt.

### 6. Verify, compress and transfer the image

After the build completes successfully, in the same tmux shell (or substitute the actual build directory):

```bash
cd "$WORK"
sha256sum -c output.img.sha256
xz -T2 -6 -k -v output.img
mv output.img.xz ARM64-Kalico-Lab-arm64.img.xz
xz -t ARM64-Kalico-Lab-arm64.img.xz
sha256sum ARM64-Kalico-Lab-arm64.img.xz > ARM64-Kalico-Lab-arm64.img.xz.sha256
```

Proceed only if the raw image checksum is OK and both compression commands succeed. Keep the original raw image until the compressed image is verified.

From Windows PowerShell, with the SSH username and IP set above, replace the example remote directory with the actual build directory:

```powershell
$Remote = "/home/builduser/ARM64-Kalico-Lab-builds/build-YYYYMMDD-HHMMSS"
$Dest = "$HOME\Downloads"
scp "${VmUser}@${VmIP}:${Remote}/ARM64-Kalico-Lab-arm64.img.xz" "$Dest"
scp "${VmUser}@${VmIP}:${Remote}/ARM64-Kalico-Lab-arm64.img.xz.sha256" "$Dest"
Get-FileHash "$Dest\ARM64-Kalico-Lab-arm64.img.xz" -Algorithm SHA256
Get-Content "$Dest\ARM64-Kalico-Lab-arm64.img.xz.sha256"
```

Compare the two SHA-256 values before using [Raspberry Pi Imager](https://www.raspberrypi.com/software/) to write the custom image to spare compatible boot media. Writing an image erases the selected storage device; double-check its identity and keep your working system and machine configuration backups. A completed build does not qualify hardware or authorize an automatic MCU reflash.

The `phase*` directories contain the lab's own historical overlays, tests and commissioning experiments; the consolidated build reuses earlier stages. `release/` is the supported entry point for the current experimental build. Historical procedures are not automatically applicable to current installations. The new lab checkout has not yet undergone an end-to-end physical image qualification.

See the [changelog](CHANGELOG.md) for lab-specific changes and [contribution guidelines](CONTRIBUTING.md) for reporting issues and proposing fixes.

## Experimental use

This is a commissioning and development project, not a production-ready distribution. Verify actual wiring, device identities, motor directions, heater protection and travel limits before activation. Do not expose the local configuration interface to the public internet; the standard setup hotspot credentials are public and the LAN wizard is intended for a trusted network.

Report lab-specific issues here rather than treating them as upstream RatOS or Kalico bugs. Please reproduce a suspected upstream issue against its original supported environment before reporting it upstream.

## Upstream projects and licensing

The upstream projects deserve full credit for their work and provide their own documentation and support independently of this lab.

- [RatOS](https://github.com/Rat-OS/RatOS) — original distribution and project.
- [RatOS Configurator](https://github.com/Rat-OS/RatOS-configurator) — configuration wizard, catalogue and printer configuration ecosystem.
- [RatOS documentation](https://os.ratrig.com/) — upstream installation and commissioning guidance.
- [Kalico](https://github.com/KalicoCrew/kalico) — independently maintained Klipper fork used in this experiment.
- [Klipper](https://github.com/Klipper3d/klipper) — upstream firmware project from which Kalico derives.
- [MainsailOS](https://github.com/mainsail-crew/MainsailOS), [Mainsail](https://github.com/mainsail-crew/mainsail), [Moonraker](https://github.com/Arksine/moonraker).
- [Beacon Klipper integration](https://github.com/beacon3d/beacon_klipper), [KlipperScreen](https://github.com/KlipperScreen/KlipperScreen), [CustoPiZer](https://github.com/OctoPrint/CustoPiZer).

The original [GPLv3 license](LICENSE) is preserved. Individual upstream components retain their applicable licenses and notices. The obsolete upstream website, legacy image-building scaffold and sponsorship graphics are no longer duplicated in the active checkout; consult the upstream projects for their current documentation and support. The original source import remains available in the Git history for provenance.

**Independent personal project. No affiliation, endorsement or official support from the RatOS team is implied.**
