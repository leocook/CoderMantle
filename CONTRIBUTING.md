# Contributing to CoderMantle

Keep changes small enough to verify with a synthetic account. Explain which client or component is affected and what the user will see. For bug reports, include the platform, tool versions, minimal reproduction, expected result and actual behavior. Follow [the security guidance](SECURITY.md) when a report may disclose private data.

## Run the suite

Use Python 3.11 or later. In the source root, run the tests without installing the CLI into your account.

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```

Tests should use temporary directories, isolated environment variables, synthetic sessions and controlled release responses. Keep live model accounts, personal credentials and real conversation files out of fixtures. If a test invokes a subprocess, isolate every client’s configuration paths as well as HOME. Use an expendable macOS account for interactive integration checks.

## Change checklist

- Reproduce the issue first. For a fix, add a test that fails on the old behavior and passes after the change.
- Verify that a preview leaves the filesystem unchanged. Test both a conflicting file and an interrupted change for installation code.
- Exercise opt-in memory separately from the default skill installation. Record tool results and model behavior separately.
- Update both README files when commands or defaults change. Keep the [workflow table](docs/workflows.md) aligned with the pinned skills.
- Review source changes and built packages for local paths, transcripts, tokens and credentials. Share only sanitized examples.

Use the version lock for reproducible upstream changes. Check each updated component against the supported clients and review third-party notices. Keep fetched repositories, dependency trees and local version caches outside distribution archives.

## Review the distribution

Install the Python build frontend in a disposable development environment. Stage only reviewed source paths. Run the following from the checkout.

```sh
python3 -m build
python3 scripts/check_release.py dist/*.whl dist/*.tar.gz
```

The check inspects staged Git blobs and both packages, including files inside the wheel. It checks common credential patterns, paths, unexpected files and required runtime resources. Review the diff yourself as well. This check cannot detect all personal or confidential text.
