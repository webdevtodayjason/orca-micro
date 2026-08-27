# Contributing to Orca Micro

This is an experimental derivative of FreeMicro. Read [ATTRIBUTION.md](ATTRIBUTION.md)
and retain upstream copyright notices when modifying its code.

## Local setup

```sh
git clone https://github.com/webdevtodayjason/orca-micro.git
cd orca-micro
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

Tests disable hardware access and must not type into applications or repaint
a developer's keyboard. Add hardware-free regression tests for changes, then
document any separate manual hardware validation. No new dependencies without
a concrete need and maintainer agreement.

## Useful contributions

- Verify Input Smart Actions with a minimal GUI PATH and explicit command consent.
- Validate ordinary-layer per-key RGB and ChatGPT coexistence on real hardware.
- Add profile-aware, fresh-status layer ownership and safe transition cleanup.
- Improve exact-slot consistency between the lighting process and focus helpers.
- Improve setup, diagnostics, packaging, and rollback.

The main integration is `src/freemicro/integrations/orca.py`; CLI wiring is in
`src/freemicro/cli.py`, terminal focus in `src/freemicro/focus.py`, and the
importable profile in `src/freemicro/profiles/`. The underlying device,
rendering, input, and state modules come from FreeMicro.

Keep changes scoped. Report unit tests and physical testing separately. Never
label the integration production-ready based only on mocked tests.

## Issues and security

Use this repository's issues for Orca Micro problems. Coordinate genuinely
upstream changes with FreeMicro rather than attributing our integration bugs
to its maintainers. See [SECURITY.md](SECURITY.md) for private reports.

Do not commit real user profiles, runtime state, device identifiers, screenshots
with private work, tokens, or raw terminal logs. Synthetic fixtures are preferred.
