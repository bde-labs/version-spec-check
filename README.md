# version-spec-check

Recompute PEP 440 version normalization and specifier decisions offline and catch rows where a stated answer is wrong.

[![Checks](https://github.com/bde-labs/version-spec-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/version-spec-check/actions/workflows/checks.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.11+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/version-spec-check version-spec-check FILE.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/version-spec-check
version-spec-check FILE.json

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/version-spec-check.git && cd version-spec-check
python3 -B -m version_spec_check samples/clean.json
bash check
```

Output of `python3 -B -m version_spec_check samples/errors.json` (exit code 1):

```text
samples/errors.json err-norm parse-normalize error: 1.0a1 vs 1.0-a1 (rule: Normalization)
samples/errors.json err-ver invalid-version error: valid-version vs 1.0_1 (rule: Normalization)
samples/errors.json err-spec-1 invalid-specifier error: valid-specifier vs ~=1 (rule: Compatible release)
samples/errors.json err-spec-2 invalid-specifier error: valid-specifier vs ==1.0+local.* (rule: Version matching)
samples/errors.json err-spec-3 invalid-specifier error: valid-specifier vs >=1.0+local (rule: Inclusive ordered comparison)
samples/errors.json err-spec-4 invalid-specifier error: valid-specifier vs ==1.*.post1 (rule: Version matching)
samples/errors.json err-excl ordered-ops error: False vs True (rule: Exclusive ordered comparison)
samples/errors.json err-compat compatible error: False vs True (rule: Compatible release)
samples/errors.json err-match match-ops error: True vs False (rule: Version matching)
samples/errors.json err-arb match-ops info: tools MAY warn on === vs ===1.0 (rule: Arbitrary equality)
samples/errors.json err-arb match-ops error: False vs True (rule: Arbitrary equality)
samples/errors.json err-pre-list prerelease-policy error: ["1.0"] vs ["1.0","1.1a1"] (rule: Handling of pre-releases)
samples/errors.json err-drift-25 prerelease-policy warn: packaging-25=False,packaging-26=True vs packaging-25=True (rule: Handling of pre-releases)
samples/errors.json err-drift-25 prerelease-policy error: False vs True (rule: Handling of pre-releases)
```

## Reference

Check synthetic Python version decisions offline with Python 3.11 or later.

Run `python3 -B -m version_spec_check samples/clean.json`. The input is a JSON object with only a `rows` list. Each row has a unique printable ASCII `id`, a `stated` answer, and exactly one of `candidate` (a string) or `candidates` (a list of strings). Unknown keys are rejected.

For normalization, `stated` is `{"normal": "canonical version"}`. The row uses `candidate` and may omit `specifier` or set it to an empty string. It cannot contain policy fields.

For a single decision, `stated` is a boolean and `specifier` is a string. Optional `policy` is `spec-default`, `allow-pre`, or `deny-pre`. Optional `stated_by` is `packaging-25` or `packaging-26`. `installed` is rejected on single-candidate rows.

For a list decision, `stated` is a list of strings and `specifier` is a string. Optional `policy` has the same values. Optional `installed` is a list of version strings. `stated_by` is not allowed. Under the default policy, matching final releases are kept. A matching pre-release is also kept if it matches an installed version by full normalized ordering key, the specifier names a pre-release, or no final release matches. Explicit policies allow or deny matching pre-releases regardless of installed versions.

Each finding is `file row-id check-id severity: expected vs stated (rule: section)`. The five check groups are `parse-normalize`, `match-ops`, `ordered-ops`, `compatible`, and `prerelease-policy`. Invalid versions and specifiers have their own findings. Exit 0 means no error findings, exit 1 means at least one error finding, and exit 2 means invalid input or command line. Input errors go to stderr; findings go to stdout.

This models PyPA specifier-library decisions, not complete pip or uv resolver choices. uv's `if-necessary` default is resolver context, not this tool's policy. For `<V`, a pre-release or dev release of `V` itself does not match unless `V` is a pre-release; so `<1.0` rejects `1.0.dev0`, but `<1.0a1` accepts `1.0a1.dev0`. A pre-release prefix such as `==1.0a1.*` produces a warning because the modeled matching behavior is deterministic while packaging 26 rejects that prefix.

## Contributing

Bug reports, false positives and new synthetic sample files are welcome. Open an issue at
https://github.com/bde-labs/version-spec-check/issues or start a thread at
https://github.com/bde-labs/version-spec-check/discussions. Run `bash check` before you send a pull request.
