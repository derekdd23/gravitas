# Probe

A one-off, read-only script for discovering what Lucid's API returns for your car.
Gravitas was built from what it found. You don't need it to run Gravitas.

It signs in, makes every read-only call it knows, decodes fields the library doesn't
define, and writes:

- `share/`: summary, report and change log, with tokens and personal details removed
- `private/`: raw replies and Sentry photos, which you should keep to yourself

It can also watch the car for a while (`WATCH_HOURS`) and log every value that changes,
which is how the extra energy fields were worked out: drive, charge and use the car's
features while it watches.

Settings are environment variables: `LUCID_USERNAME`, `LUCID_PASSWORD`, `LUCID_REGION`
(default `us`), `OUTPUT_DIR`, `WATCH_HOURS` (0 = one pass), `WATCH_EVERY_MINUTES`,
`SENTRY_DAYS`, `DOWNLOAD_PHOTOS`.

```sh
pip install lucidmotors==1.5.0
LUCID_USERNAME='you@example.com' LUCID_PASSWORD='your password' OUTPUT_DIR=./probe-output python probe/probe.py
```

`test_probe.py` runs it offline against fake replies and fails if any token, password or
personal detail ends up in `share/`.
