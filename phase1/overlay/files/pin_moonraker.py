"""Add a firmware pin to a pristine MainsailOS Moonraker configuration.

Do not rewrite unrelated settings or silently override an existing policy.
"""
import argparse
import re
from pathlib import Path


def pin_config(text: str, commit: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Expected a complete lowercase Git commit SHA")
    # Moonraker uses INI-style section headings. Match only a real heading,
    # including optional whitespace/comments; leave other text intact.
    header = re.compile(
        r"(?m)^[ \t]*\[\s*update_manager\s+klipper\s*\][ \t]*(?:[#;][^\n]*)?$"
    )
    matches = list(header.finditer(text))
    block = "[update_manager klipper]\nchannel: dev\npinned_commit: " + commit + "\n"
    if matches:
        if len(matches) == 1 and text[matches[0].start():].strip() == block.strip():
            return text
        raise ValueError("Existing Klipper update policy found; review manually")
    return text.rstrip("\n") + "\n\n" + block


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("commit")
    args = parser.parse_args()
    if args.config.is_symlink() or not args.config.is_file():
        parser.error("Expected an existing regular Moonraker configuration")
    with args.config.open("r", encoding="utf-8", newline="") as stream:
        original = stream.read()
    updated = pin_config(original, args.commit)
    if updated != original:
        # The base image is offline. Preserve file ownership and mode.
        with args.config.open("w", encoding="utf-8", newline="") as stream:
            stream.write(updated)


if __name__ == "__main__":
    main()
