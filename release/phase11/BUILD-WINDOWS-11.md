# Building a RatOS-Kalico ARM64 image on Windows 11 with an Ubuntu VM

This guide describes the local build workflow used for RatOS-Kalico. Windows
11 is the workstation, Ubuntu is the build host, and CustoPiZer customizes the
original MainsailOS ARM64 image inside Docker. QEMU enables ARM64 programs to
run during the build on an x86-64 PC. The resulting image is for a Raspberry Pi
(or compatible Compute Module), not for the Windows PC or the Linux VM.

This is the Phase 11 private-development workflow. An image build does not
activate a printer, qualify hardware or flash an MCU. No GitHub Actions minutes
are required. The instructions assume a fresh dedicated VM; do not replace a
working build environment unnecessarily.

## 1. Requirements

| Item | Recommended |
| --- | --- |
| Windows | Windows 11 Pro or Enterprise, x86-64, with Hyper-V |
| CPU | Hardware virtualization enabled in UEFI/BIOS; 6–12 VM vCPUs if available |
| VM memory | 8 GiB minimum recommended; 12–16 GiB preferred when the host can spare it |
| VM storage | 150 GiB dynamically expanding VHDX, on an SSD with sufficient real free space |
| Linux guest | Ubuntu 24.04 LTS amd64 Server or Desktop (recommended starting point) |
| Free space within Ubuntu | At least 35 GiB per build, 50 GiB or more recommended |
| Network | Internet access for the guest; SSH access from Windows |
| Software | Git, Python 3, Docker Engine, QEMU/binfmt, xz, and optionally tmux |

Windows 11 Home does not include the full Hyper-V role. A separate Linux VM
in another hypervisor or a dedicated Linux machine is an alternative, provided
it supports the required Docker loop devices, mounting and ARM64 emulation.
Those alternatives have not been independently qualified by this project.
Windows on ARM and WSL2 are outside this guide's tested workflow.

If an Ubuntu build VM already works, skip directly to section 4.

## 2. Create the Ubuntu VM in Hyper-V

### Enable Hyper-V (Windows)

Enable AMD-V/SVM or Intel VT-x in UEFI/BIOS if virtualization is disabled.
Run PowerShell **as Administrator**:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V -All
```

Restart Windows when prompted. Open **Hyper-V Manager** from the Start menu.
See [Microsoft's Hyper-V installation guide](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v).

### Install Ubuntu

1. Download the official **amd64** ISO of [Ubuntu Server](https://ubuntu.com/download/server)
   or [Ubuntu Desktop](https://ubuntu.com/download/desktop). Verify the download
   against the Ubuntu SHA-256 checksums. The ISO is the guest OS, not the ARM64
   target image.
2. In Hyper-V Manager, choose **New > Virtual Machine**. Use a descriptive name,
   for example `RatOS-Kalico-Build`.
3. Choose Generation 2, allocate RAM (prefer fixed memory during builds), and
   connect the network adapter to the **Default Switch** (NAT/DHCP). An external
   virtual switch may be used if the administrator requires a stable LAN address.
4. Create a 150 GiB VHDX (dynamic or fixed). The actual Windows disk must have
   sufficient free space as the virtual disk expands.
5. Attach the Ubuntu ISO to the virtual DVD drive. Open VM settings, then
   **Security**, leave Secure Boot enabled and select **Microsoft UEFI Certificate
   Authority** for Linux. Under **Firmware**, place DVD before the virtual disk
   for installation. Assign the recommended number of virtual processors.
6. Start the VM, open its console, install Ubuntu onto the virtual disk, and
   create a normal user with sudo access. For Ubuntu Server, the installer can
   enable OpenSSH. When installation finishes, remove/eject the ISO and boot
   from the virtual disk.

Microsoft reference: [Generation 2 security settings](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/learn-more/generation-2-virtual-machine-security-settings-for-hyper-v).
If the ISO does not boot, verify the ISO architecture and checksum, DVD boot
order and Linux Secure Boot template before changing security settings.

## 3. Connect from Windows (SSH)

Run the following in the **Ubuntu VM console**:

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
hostname -I
ip -4 addr show
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Record the actual VM IPv4 address and the ED25519 fingerprint. On Windows,
verify that the Hyper-V VM is running (Administrator PowerShell):

```powershell
Get-VM
Get-VMNetworkAdapter -VMName "RatOS-Kalico-Build" | Select-Object -ExpandProperty IPAddresses
```

From a normal Windows PowerShell, connect using the account you created:

```powershell
$VmUser = "builduser"       # Replace with the Ubuntu username
$VmIP = "172.20.100.10"    # Example only: replace with the actual VM IP
ssh "$VmUser@$VmIP"
```

Check the first-connection fingerprint against the VM console before trusting
it. The Default Switch can reassign IP addresses after a reboot. If an SSH host
key changes, verify the new fingerprint directly in the VM console first; only
then remove the obsolete exact host entry with `ssh-keygen -R $VmIP` in
PowerShell, and reconnect. Do not disable SSH host-key checking.

All shell commands in the following sections run inside Ubuntu over SSH (or
its local console), except where explicitly labelled Windows PowerShell.

## 4. Prepare the Ubuntu build environment

On a fresh Ubuntu VM, install the host tools and Ubuntu-packaged Docker Engine:

```bash
sudo apt update
sudo apt install -y git curl ca-certificates python3 xz-utils tmux \
  docker.io qemu-user-static binfmt-support
sudo systemctl enable --now docker
sudo docker version
sudo docker run --rm hello-world
```

If Docker Engine is already installed and working, keep it; do not install
another Docker package over an existing installation. For Docker's own package
repository, follow the [official Ubuntu installation instructions](https://docs.docker.com/engine/install/ubuntu/)
instead of mixing packaging methods. The project invokes `sudo docker` from
Linux; Docker Desktop on Windows is not required.

Enable and check the ARM64 interpreter:

```bash
sudo update-binfmts --enable qemu-aarch64
cat /proc/sys/fs/binfmt_misc/qemu-aarch64
sudo docker run --rm --platform linux/arm64 ubuntu:24.04 uname -m
```

The interpreter should be enabled and the registration flags should include
`F` (fix-binary). The last command must print `aarch64`, even though `uname -m`
on the VM itself prints `x86_64`. If registration fails, check that the QEMU
package and `binfmt_misc` are installed and follow the [Docker multi-platform
build documentation](https://docs.docker.com/build/building/multi-platform/).
Do not continue until the ARM64 test works.

Check loop support and make sure the CustoPiZer container is available:

```bash
sudo modprobe loop
sudo losetup -f
sudo docker pull ghcr.io/octoprint/custopizer:main
sudo docker image inspect ghcr.io/octoprint/custopizer:main \
  --format '{{json .RepoDigests}}'
```

The current build wrapper uses the `main` tag, which is mutable; record the
resolved container digest for troubleshooting and build provenance. The source
and original base image are pinned. Full bit-for-bit reproducibility is not
claimed (APT packages and the container can change over time).

The build needs a privileged container to mount and modify the disk image.
Only run trusted reviewed source in the dedicated VM, and do not attach the
printer or unrelated removable drives to the guest. The ARM64 Node, pnpm,
firmware build tools and Python environments are installed by the image
scripts; do not install host Windows versions as a substitute.

## 5. Obtain ARM64 Kalico Lab source

The repository is private during Phase 11. Use a GitHub account with explicitly
granted read access. GitHub account passwords are not accepted for HTTPS Git.
For a new VM, use an existing authorized SSH key or GitHub CLI with browser
approval (do not put tokens in shell commands or repository URLs):

```bash
sudo apt install -y gh
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git
gh auth status
```

In a headless SSH session, copy the displayed device code and URL into a browser
on Windows if Ubuntu cannot open it; complete authorization in the browser.
Then clone the main branch:

```bash
git clone --branch main --single-branch \
  https://github.com/sergelhr/ARM64-Kalico-Lab.git ~/ARM64-Kalico-Lab
cd ~/ARM64-Kalico-Lab
git rev-parse HEAD
```

For an existing repository, use `git fetch origin main` and create
an unused detached worktree with `git worktree add --detach
~/ARM64-Kalico-Lab FETCH_HEAD` (run the command on one line). Do not reset a
working checkout that contains local changes. Record the full commit hash for
each build; for an exact release, select its reviewed commit instead of a
moving branch. When public release access is available, authentication is not
required for a public clone.

## 6. Download and verify the original MainsailOS image

Run in the Phase 11 checkout. The release lockfile defines the exact base
archive URL and hash, currently MainsailOS 3.0.2 Raspberry Pi ARM64.

```bash
cd ~/ARM64-Kalico-Lab
source phase1/overlay/files/versions.env
BASE="$HOME/RatOS-Kalico-builds/base"
mkdir -p "$BASE"
if [ ! -e "$BASE/input.img.xz" ]; then
  curl -fL --retry 3 "$MAINSAILOS_IMAGE_URL" -o "$BASE/input.img.xz.part" &&
    mv "$BASE/input.img.xz.part" "$BASE/input.img.xz"
fi
printf '%s  %s\n' "$MAINSAILOS_IMAGE_SHA256" "$BASE/input.img.xz" | sha256sum -c -
```

Expected result: `input.img.xz: OK`. If verification fails, stop and obtain the
correct base archive. Do not use a previous RatOS-Kalico image as the base and
do not bypass the hash verification. The local build script decompresses the
archive into a new workspace, leaving the original untouched.

## 7. Build the image locally

Check available resources and ensure no other build is running:

```bash
free -h
df -h "$HOME"
sudo docker ps
```

Start a persistent terminal so the job can run even if SSH disconnects:

```bash
tmux new -s ratos-build11
```

Inside tmux, run the following (choose `vcore` for the V-Core identity or
`voron` for the Voron identity):

```bash
cd ~/ARM64-Kalico-Lab
WORK="$HOME/RatOS-Kalico-builds/phase11-$(date +%Y%m%d-%H%M%S)"
echo "Build workspace: $WORK"
sudo -v
bash release/build-local.sh --printer vcore \
  "$HOME/RatOS-Kalico-builds/base/input.img.xz" "$WORK"
```

Use a new empty workspace for every attempt. The wrapper validates the source,
checks space and base hash, assembles the overlays, runs Docker/CustoPiZer,
and checks all completion markers before producing the output checksum. This
can take a long time under QEMU. Do not assume that a quiet Next.js type-check
step has failed; inspect CPU, memory and logs first.

Detach tmux with **Ctrl+B**, then **D**. Reconnect from Windows with SSH and run:

```bash
tmux attach -t ratos-build11
```

A successful build ends with `Build complete: .../output.img`. The output is
a raw Raspberry Pi ARM64 disk image. The printer identity setting does not
establish full hardware compatibility or print qualification.

## 8. Verify and compress the completed image

In the completed build directory printed by the wrapper (substitute its actual
path if connecting from a new shell):

```bash
cd "$WORK"
sha256sum -c output.img.sha256
ls -lh output.img
```

Proceed only if the checksum is OK and the build reported completion. Create
an XZ archive, keeping the raw image for rollback and verification:

```bash
xz -T4 -6 -v -k output.img
mv output.img.xz RatOS-Kalico-Phase11-arm64.img.xz
xz -t RatOS-Kalico-Phase11-arm64.img.xz
sha256sum RatOS-Kalico-Phase11-arm64.img.xz \
  > RatOS-Kalico-Phase11-arm64.img.xz.sha256
ls -lh *.xz*
```

Reduce the compression threads on a low-memory VM. If desired, independently
check that the decompressed bytes match the original image with
`xz -dc RatOS-Kalico-Phase11-arm64.img.xz | sha256sum` and compare against
`output.img.sha256`. Do not interrupt a running compression and treat a partial
archive as complete.

## 9. Transfer to Windows and flash spare media

Use FileZilla in **SFTP** mode (VM IP, SSH port 22, Ubuntu user), or Windows
PowerShell with SCP. Use the actual directory printed by the build, not the
example timestamp:

```powershell
# Replace the example Ubuntu directory with the actual completed workspace.
$Remote = "/home/builduser/RatOS-Kalico-builds/phase11-YYYYMMDD-HHMMSS"
$Dest = "$HOME\Downloads"
scp "${VmUser}@${VmIP}:${Remote}/RatOS-Kalico-Phase11-arm64.img.xz" "$Dest"
scp "${VmUser}@${VmIP}:${Remote}/RatOS-Kalico-Phase11-arm64.img.xz.sha256" "$Dest"
(Get-FileHash "$Dest\RatOS-Kalico-Phase11-arm64.img.xz" -Algorithm SHA256).Hash
Get-Content "$Dest\RatOS-Kalico-Phase11-arm64.img.xz.sha256"
```

Compare the two SHA-256 values (letter case is irrelevant). Transfer privately
until public-release approval. Never distribute an image containing credentials,
private calibration files or unique device identifiers.

Use [Raspberry Pi Imager](https://www.raspberrypi.com/software/) to select the
local custom `.img.xz` and write it to the correct spare SD card or supported
Compute Module boot medium. A write erases the selected storage device; double
check its identity and keep the previous working system intact. Follow the
official Compute Module procedure for eMMC media that require USB boot mode.
On first boot verify the build manifest, access the Configurator and commission
the actual connected hardware. An offline build is not permission to move,
heat or print; do not automatically reflash already matching MCU firmware.

## 10. Troubleshooting and disk cleanup

| Symptom | Check |
| --- | --- |
| Ubuntu ISO does not boot | Generation 2 DVD boot order, amd64 ISO checksum, Linux certificate template |
| SSH connection fails | Start VM, obtain current DHCP IP from its console, check `systemctl status ssh` |
| GitHub rejects credentials | Check private repo access and `gh auth status`; do not use account password |
| `Exec format error` | Repeat ARM64 Docker test and inspect QEMU registration |
| `failed to setup loop device` | Check `sudo losetup -f`, loop module, free storage and running containers |
| `At least 35 GiB free required` | Free or expand Ubuntu storage and verify real Windows VHDX space |
| Next.js appears stuck | Check `free -h`, `df -h`, `top`, and the build log; outdated Browserslist alone is only a warning |
| `ratos-configurator@2.1.0` in build output | This is package metadata; the exact pinned source commit is authoritative |
| Build interrupted or failed | Keep the log, inspect `sudo docker ps -a`, then retry in a fresh workspace after resolving the error |

Useful commands (in Ubuntu):

```bash
df -h "$HOME"
du -h --max-depth=1 ~/RatOS-Kalico-builds | sort -h
sudo docker system df
sudo docker ps
```

Only after confirming no build is active, review old intermediate raw inputs
and remove them individually with confirmation:

```bash
find ~/RatOS-Kalico-builds -mindepth 2 -maxdepth 2 -type f \
  -name input.img -ok sudo rm -- {} \;
```

Keep `base/input.img.xz`, a verified working release image, its checksum,
configuration backups and any required firmware binaries. Do not blindly
prune all Docker volumes, remove active loop mappings or delete an entire
build tree. Space freed inside Ubuntu does not automatically shrink the
Windows VHDX; compacting or expanding VHDX files is a separate Hyper-V task
that should be done with the VM shut down and backed up.

## References

- [Phase 11 development and release guide](README.md)
- [Tested hardware and configuration](TESTED-HARDWARE.md)
- [CustoPiZer](https://github.com/OctoPrint/CustoPiZer)
- [MainsailOS](https://github.com/mainsail-crew/MainsailOS)
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
- [Multi-platform builds and QEMU](https://docs.docker.com/build/building/multi-platform/)
- [Hyper-V installation](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v)

The guide is based on the project's existing Ubuntu VM workflow. The new
step-by-step clean-VM installation has not been independently executed end to
end as part of this documentation change. Package availability and Hyper-V
menus can vary by distribution and Windows release.
