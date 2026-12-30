#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only comparison of the image's pinned Kalico commit and upstream main.

This never downloads executable code, changes the live runtime, restarts a
service, flashes an MCU or treats a differing upstream SHA as a trusted update.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

UPSTREAM = 'https://github.com/KalicoCrew/kalico.git'
REF = 'refs/heads/main'
SHA = re.compile(r'[0-9a-f]{40}', re.ASCII)


def image_pin(path):
    prefix = 'KALICO_COMMIT='
    values = [line[len(prefix):] for line in path.read_text().splitlines()
              if line.startswith(prefix)]
    if len(values) != 1 or not SHA.fullmatch(values[0]):
        raise ValueError('Expected exactly one full KALICO_COMMIT in the image manifest')
    return values[0]


def upstream_head(run=subprocess.run):
    result = run(['git', 'ls-remote', '--exit-code', UPSTREAM, REF],
                 capture_output=True, text=True, timeout=30, check=True,
                 cwd='/')
    rows = result.stdout.splitlines()
    if len(rows) != 1:
        raise ValueError('Unexpected upstream response')
    fields = rows[0].split('\t')
    if len(fields) != 2 or fields[1] != REF or not SHA.fullmatch(fields[0]):
        raise ValueError('Invalid upstream commit or ref')
    return fields[0]


def report(pin, head):
    if not SHA.fullmatch(pin) or not SHA.fullmatch(head):
        raise ValueError('Invalid commit identity')
    return {'image_pin': pin, 'upstream_main': head,
            'status': 'matches' if pin == head else 'different-candidate-needs-review',
            'upstream': UPSTREAM, 'ref': REF, 'ancestry_verified': False,
            'runtime_verified': False, 'update_applied': False,
            'requires_qualified_release': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path('/etc/ratos-kalico-build'),
                        help='Image manifest or source versions.env (on the build VM)')
    args = parser.parse_args()
    try:
        print(json.dumps(report(image_pin(args.manifest), upstream_head()), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'unavailable', 'error': str(exc),
                          'update_applied': False}, indent=2))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
