# Contributing to ARM64 Kalico Lab

This is a personal, experimental ARM64 integration project, separate from official RatOS, Kalico and MainsailOS development. Contributions and constructive feedback are welcome, without any guarantee of support or turnaround.

## Issues

Use this repository's [issue tracker](https://github.com/sergelhr/ARM64-Kalico-Lab/issues) for reproducible lab-specific problems. Include the exact lab commit or image version, host and printer hardware, relevant configuration, expected behavior, observed behavior and steps to reproduce. Remove passwords, tokens, private network details and unique device identifiers from logs and screenshots.

Do not report lab-specific failures as upstream bugs. If an issue also occurs in an upstream-supported environment, follow that project's own reporting process. Upstream documentation and credits are in the [README](README.md).

## Pull requests

- Discuss substantial changes before investing in them.
- Use a focused branch and open a pull request against `main`.
- Explain the problem, change, affected hardware and tests. Preserve upstream copyright and license notices and identify any adapted upstream source.
- Run the offline source validation from the repository root: `bash release/validate.sh`. Record any skipped tests. Do not equate static tests with hardware qualification.
- For firmware, heaters, motion or power-control changes, document hardware-specific assumptions, failure handling and rollback. Never claim a test was performed unless it was.
- Sign off contributions with `git commit -s` if submitting them, certifying the [Developer Certificate of Origin](.github/DEVELOPER_CERTIFICATE_OF_ORIGIN.md).

The build is intentionally local; a pull request does not automatically launch an image build or flash hardware. See the [build guide](release/phase11/BUILD-WINDOWS-11.md).

Please follow the [Code of Conduct](.github/CODE_OF_CONDUCT.md). The root [GPLv3 license](LICENSE) and existing component-specific licenses and notices apply.
