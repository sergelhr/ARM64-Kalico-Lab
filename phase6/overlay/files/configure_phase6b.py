"""Append reviewed Phase 6 update policies without overwriting existing sections."""
import argparse
import re
from pathlib import Path


def configure(text: str, beacon: str, screen: str, moonraker: str) -> str:
    for sha in (beacon, screen, moonraker):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("Expected complete lowercase commit SHA")
    # Refuse to overwrite existing update policy, including differently spaced headers.
    blocks = {
        "moonraker": f"""[update_manager moonraker]
channel: dev
pinned_commit: {moonraker}
""",
        "beacon": f"""[update_manager beacon]
type: git_repo
channel: dev
primary_branch: master
path: ~/beacon_klipper
origin: https://github.com/beacon3d/beacon_klipper.git
virtualenv: ~/klippy-env
requirements: requirements.txt
is_system_service: False
managed_services: klipper
pinned_commit: {beacon}
""",
        "KlipperScreen": f"""[update_manager KlipperScreen]
type: git_repo
channel: dev
primary_branch: master
path: ~/KlipperScreen
origin: https://github.com/KlipperScreen/KlipperScreen.git
virtualenv: ~/.KlipperScreen-env
requirements: scripts/KlipperScreen-requirements.txt
system_dependencies: scripts/system-dependencies.json
managed_services: KlipperScreen
pinned_commit: {screen}
""",
    }
    # Do NOT use Beacon install_script: its upstream installer invokes firmware updates.
    headings = list(re.finditer(r"(?m)^[ \t]*\[([^\]\n]+)\][ \t]*(?:[#;][^\n]*)?$", text))
    missing = []
    for name, block in blocks.items():
        matches = [i for i, h in enumerate(headings)
                   if " ".join(h.group(1).split()).casefold() == ("update_manager " + name).casefold()]
        if not matches:
            missing.append(block)
            continue
        if len(matches) != 1:
            raise ValueError(f"Duplicate update policy: {name}")
        i = matches[0]
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        if text[headings[i].start():end].strip() != block.strip():
            raise ValueError(f"Existing update policy for {name}; manual review required")
    if not missing:
        return text
    return text.rstrip("\n") + "\n\n" + "\n".join(missing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("beacon")
    parser.add_argument("screen")
    parser.add_argument("moonraker")
    a = parser.parse_args()
    if a.config.is_symlink() or not a.config.is_file():
        parser.error("Expected existing regular Moonraker config")
    text = a.config.read_text(encoding="utf-8")
    new = configure(text, a.beacon, a.screen, a.moonraker)
    if new != text:
        a.config.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    main()
