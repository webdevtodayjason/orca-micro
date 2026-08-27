# Orca Micro setup and troubleshooting

Start with the [project README](../README.md). This integration is experimental:
importing the profile and running a helper from a terminal have been verified;
the physical Smart Action path, live RGB, and unattended operation have not.

## 1. Install and check Orca

Install this repository, not the upstream PyPI package:

```sh
git clone https://github.com/webdevtodayjason/orca-micro.git
cd orca-micro
pipx install --editable .
freemicro --version
orca status --json
command -v orca
command -v freemicro
```

Do not force-replace an existing FreeMicro installation without backing up its
configuration and deciding which version should own the shared command.

## 2. Import the Input profile

Back up your existing profile first, then import
[`ChatGPT-Orca-profile.json`](../src/freemicro/profiles/ChatGPT-Orca-profile.json)
in Work Louder Input. Choose **ChatGPT + Orca v2**.

- Layer 1: ChatGPT's vendor mapping.
- Layer 2: editable Orca Smart Actions and basic navigation.
- Layer 3: reserved, unassigned.

A short touch cycles layers. Long-hold communications mode selects Bluetooth
hosts or USB instead. Do not confuse the editor's selected layer with the
device's active profile/layer.

A layer with `KV_OAI_*` keycodes is treated as ChatGPT-managed by Input. This
is why layer 2 uses `SA_*` Smart Actions instead. Older versions of our profile
duplicated the vendor layout and showed the ChatGPT lock on both layers.

## 3. Verify the six buttons before adding lighting

With Orca running:

```sh
freemicro orca-focus 1
```

This is a real action: it asks Orca to select a workspace terminal. It does not
access the keyboard or start a background process. Its printed success message
does not yet prove that the asynchronous Orca switch succeeded; check the UI.

In Input, review and explicitly enable command Smart Actions. This permission
is separate from macOS Input Monitoring and from the bridge process.

GUI applications do not necessarily inherit your terminal PATH. Use the actual
paths printed by `command -v` in each Smart Action. Example:

```sh
FREEMICRO_ORCA_COMMAND="/usr/local/bin/orca" "$HOME/.local/bin/freemicro" orca-focus 1
```

Repeat for slots 2–6. The supplied profile assumes the usual pipx executable
location; adapt it if your install differs. Keep Input running. Press a physical
Agent key and verify that it selects the same slot as the shell command.

If it fails, inspect Input's command consent, active profile, device sync, and
logs. Do not assume the lighting daemon will fix a button-launch problem.

The remaining keycodes are provisional. Some keys are intentionally unassigned.
Generic Enter/Escape are not targeted approval/rejection APIs.

## 4. Optional AppSense

On the Orca layer, click the link icon, choose **Auto detect**, and keep Orca
focused for five seconds. This uses Input's existing app-to-layer switching.
The exported profile intentionally omits local application-link IDs.

Verify switching in both directions. No claim of seamless coexistence is made:
the bridge's current layer polling is best-effort, and other apps may repaint
the same LEDs.

## 5. Experimental lighting: supervised testing only

Input executes the profile's Smart Actions. The bridge separately reads Orca
state and sends lighting messages to the hardware.

```sh
freemicro run --orca --dry-run --seconds 15
```

Lighting is off in the default configuration. `--dry-run` disables FreeMicro's
key delivery only; it does not disable configured lighting or independently
executed Input commands. Review your configuration before running it.

Only after the button path works and you want to test RGB:

```sh
freemicro lights --enable
freemicro run --orca --seconds 30
```

This enables real hardware writes. Watch the physical LEDs, check that the
right workspace gets the right key, and switch away from the Orca layer.
Stop if ChatGPT's colors are overwritten. Layer polling is not an exclusive
ownership guarantee; status timeouts, profile fencing, and shutdown/held-key
cleanup require further work.

```sh
freemicro lights --disable
```

## 6. Automatic startup, after supervised validation

The inherited login-daemon mechanism exists, but has not been acceptance-tested
for Orca. Prefer manual bounded runs until layer/coexistence behavior is proven.

When ready, merge this section into `~/.freemicro/config.json` without replacing
unrelated settings:

```json
{
  "integrations": {
    "orca": {
      "enabled": true,
      "layer_index": 1
    }
  }
}
```

The index is zero-based: `1` means the second visible layer. The current gate
checks the layer index, not which imported keyboard profile owns that layer.

```sh
freemicro daemon install
freemicro daemon status
freemicro daemon logs
```

The daemon needs its own macOS Input Monitoring permission and a working Orca
CLI path in its launch environment. A PATH fixed in Input's Smart Actions is not
automatically a PATH fix for launchd. Do not treat installation as proof of
operation. Once validated, the daemon starts at login and reconnects in the
background; no daily terminal command should be needed.

## Update or roll back

For an editable checkout, stop the bridge, update a clean checkout with
`git pull --ff-only`, and reinstall it if metadata changed. `freemicro update`
in this derivative only prints source-update guidance; it does not install the
upstream PyPI package.

To stop automatic operation:

```sh
freemicro daemon uninstall
freemicro lights --disable
```

Restore your saved profile in Input. To remove the Python tool while keeping
your configuration, use `pipx uninstall freemicro`. Avoid the broader inherited
`freemicro uninstall` unless you intend to remove FreeMicro settings/hooks too.

## Reporting results

Open an issue on this repository with macOS/Input/Orca/firmware versions,
transport, active profile/layer, and which exact check passed or failed.
Redact terminal output, project paths, serial numbers, credentials, and command
payloads before sharing logs.
