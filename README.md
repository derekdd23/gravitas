# Gravitas

A self-hosted dashboard and phone alerts for your Lucid Gravity (it works with the Air too).
Gravitas reads your car's data from Lucid's servers with your own Lucid account, keeps
the history on your own computer or NAS, and never shares it with anyone else.

It is **read-only**: it never unlocks, wakes, opens or changes anything on the car.

> Gravitas is an independent project. It is not made, endorsed or supported by Lucid Group.
> It uses Lucid's unofficial app API through
> [python-lucidmotors](https://github.com/nshp/python-lucidmotors), so a change on Lucid's
> side can break it at any time.

## What you get

| Page | What's on it |
|---|---|
| **Car** | Everything the car reports: Status cards with plain labels and units, a searchable list of every field (including ones python-lucidmotors doesn't name yet), and the raw reply of each call as JSON, with a switch to hide personal details |
| **Overview** | Battery and range, the range at your real driving, range held back by the cold, your efficiency, live battery power, locks, doors and windows, Sentry (and why it's paused), Keep Climate, lights left on, a map of where the car is, tire pressures, recent alerts |
| **3D view** | A generic car in your paint, trim, wheels, interior and seat layout, showing open doors, windows, frunk and liftgate, the charge cable, lights, folded mirrors, heated or cooled seats and ride height. Drag to turn it, tap a part for details |
| **Trips** | Every drive is recorded automatically, with a map, speed and power charts, energy used, efficiency and cost. A wrong trip can be deleted |
| **Charging** | Every session, with energy added, power curve, cost, home versus public, and your charging accounts |
| **Health & trends** | Battery health, efficiency by day and month, tire pressures over 30 days, software updates and release notes |
| **Alerts** | Phone alerts through [ntfy](https://ntfy.sh), 17 kinds, each can be switched on or off, with the numbers (battery %, reminder time, minutes, tire pressure) editable right in the list |
| **Settings** | Your Lucid sign-in, electricity prices (including a night rate), home location, place names, units, time zone, map style, a password for the page, how often to check. Everything can be changed here |

Alerts include charging finished or stopped early, low battery, not plugged in at night,
left unlocked or open, a low tire, alarm or Sentry triggered, someone left in the car,
Keep Climate or pet mode switching off or being limited, Sentry unable to record (USB drive
full or faulty), headlights or hazards left on, the car's own battery and powertrain warnings,
a software update, and Gravitas losing its connection to Lucid.

Gravitas checks Lucid's servers every 30 seconds while you drive, every minute while
charging or awake, and every 3 minutes while the car is asleep. You can change these.
Checking doesn't wake the car or use its battery.

## Set it up

You need a computer that stays on (a NAS, a Raspberry Pi 4 or newer, a home server)
with [Docker](https://docs.docker.com/get-docker/).

### With Docker Compose

```sh
git clone https://github.com/derekdd23/gravitas.git
cd gravitas
cp .env.example .env      # optional: everything in it can be set on the page instead
docker compose up -d
```

Open `http://<that-computer>:8790` and sign in on the Settings page with the email and
password you use for the Lucid app. A ready-made image for Intel/AMD and ARM
(`ghcr.io/derekdd23/gravitas:latest`) is published after every change, so nothing is
built on your machine.

### With Dockge, Portainer or another compose manager

Create a stack and paste this in. You can leave the stack's `.env` box empty and set
everything on the Gravitas page, or copy starting values from `.env.example` into it:

```yaml
services:
  gravitas:
    image: ghcr.io/derekdd23/gravitas:latest
    container_name: gravitas
    restart: unless-stopped
    ports:
      - "8790:8790"
    env_file:
      - path: .env
        required: false
    labels:
      - com.centurylinklabs.watchtower.enable=true
    volumes:
      - ./data:/data
```

To update by hand, click **Update** in Dockge (or run `docker compose pull && docker compose up -d`).

### Automatic updates

Run the maintained fork of [Watchtower](https://github.com/nicholas-fedor/watchtower)
as its own stack. With these settings it only touches containers labelled
`com.centurylinklabs.watchtower.enable=true`, checks once a night, and removes the old image:

```yaml
services:
  watchtower:
    image: nickfedor/watchtower:latest
    container_name: watchtower
    restart: unless-stopped
    environment:
      TZ: America/New_York            # your time zone
      WATCHTOWER_LABEL_ENABLE: "true"
      WATCHTOWER_SCHEDULE: "0 0 4 * * *"   # 4:00 every day (six fields: seconds first)
      WATCHTOWER_CLEANUP: "true"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
```

Your history is kept in the data folder, so updating loses nothing.

### Without Docker

Python 3.12 or newer:

```sh
pip install -r requirements.txt
DATA_DIR=./data python -m app.main      # reads ./.env too, if there is one
```

To build the image yourself: `docker build -t gravitas .`

### First steps in the app

1. In **Settings › Lucid account**, sign in with your Lucid app email and password.
2. In **Settings › Password for this page**, turn on a password if anyone else can reach
   your network.
3. While the car is parked at home, click **Car is at home: use this spot** on the
   Overview, so trips and charging can say "Home" and use your home electricity price.
4. Set your electricity price per kWh in Settings.
5. In **Alerts**, follow the three steps to get alerts on your phone.

## Settings

Everything can be changed on the web page, including your Lucid sign-in and the page
password. If you'd rather keep settings in a file, every setting also has a variable for
your `.env` file (see [`.env.example`](.env.example)). Those are **starting values**:
anything you change on the page wins, and **Reset** next to a changed setting goes back to
the `.env` value. Restart Gravitas after editing `.env`.

**Lucid and the computer**

| Variable | Default | What it's for |
|---|---|---|
| `LUCID_USERNAME`, `LUCID_PASSWORD` | | Your Lucid app sign-in (or sign in on the page) |
| `LUCID_REGION` | `us` | `us`, `eu`, `sa` or `me` |
| `LUCID_VIN` | | Pick a car if your account has more than one |
| `TZ` | `UTC` | Your time zone, for example `America/Los_Angeles` |
| `WEB_PORT`, `DATA_PATH` | `8790`, `./data` | Port and data folder (used by `docker-compose.yml`; these two can't be changed on the page) |
| `WEB_PASSWORD`, `WEB_USERNAME` | none, `gravitas` | Ask for a password before showing the page |
| `RESET_WEB_PASSWORD` | | Set to `yes` and restart to remove a page password you forgot, then take it out |
| `MAP_TILE_URL`, `MAP_ATTRIBUTION` | OpenStreetMap, darkened | A different map style |
| `CARTO_KEY` | | A free [CARTO key](https://carto.com/basemaps/apikey/) for CARTO's dark map instead |

**Electricity and money**

| Variable | Default | What it's for |
|---|---|---|
| `ELECTRICITY_PRICE` | `0.17` | Home price per kWh |
| `NIGHT_PRICE` | | A cheaper night price; setting it turns the night rate on |
| `NIGHT_START`, `NIGHT_END` | `23`, `7` | Night rate hours (0–23) |
| `PUBLIC_CHARGING_PRICE` | `0.48` | Estimate for public charging per kWh (each session can be edited) |
| `CURRENCY` | `$` | Currency symbol |

**Home and display**

| Variable | Default | What it's for |
|---|---|---|
| `HOME_LATITUDE`, `HOME_LONGITUDE` | | Your home, instead of clicking "Use this spot" |
| `HOME_RADIUS_METERS` | `150` | How close counts as Home |
| `UNITS` | `us` | `us` (miles, °F, psi) or `metric` (km, °C, bar) |
| `PLACE_NAMES` | `on` | Name trip places with OpenStreetMap |
| `APP_URL` | | The address alerts open when tapped |

**Alerts**

| Variable | Default | What it's for |
|---|---|---|
| `NTFY_SERVER`, `NTFY_TOPIC`, `NTFY_TOKEN` | ntfy.sh, a private topic made for you, none | Where alerts go |
| `LOW_BATTERY_PERCENT` | `20` | Low battery alert |
| `PLUGIN_REMINDER_PERCENT`, `PLUGIN_REMINDER_HOUR` | `50`, `21` | "Not plugged in" reminder at home |
| `UNLOCKED_MINUTES`, `OPEN_MINUTES` | `10`, `10` | How long before "left unlocked" and "left open" |
| `TIRE_LOW_PSI` | `36` | Low tire alert |
| `ALERT_CHARGE_DONE`, `ALERT_CHARGE_PROBLEM`, `ALERT_LOW`, `ALERT_PLUGIN`, `ALERT_UNLOCKED`, `ALERT_OPEN`, `ALERT_TIRE`, `ALERT_ALARM`, `ALERT_OCCUPANT`, `ALERT_UPDATE`, `ALERT_FAULT`, `ALERT_BATTERY_WARNING`, `ALERT_KEEP_CLIMATE`, `ALERT_SENTRY_USB`, `ALERT_LIGHTS`, `ALERT_HOME`, `ALERT_APP` | all `on` except `ALERT_HOME` | Turn single alerts `on` or `off` |

**Checking and history**

| Variable | Default | What it's for |
|---|---|---|
| `CHECK_DRIVING_SECONDS` | `30` | How often to check while driving |
| `CHECK_CHARGING_SECONDS` | `60` | While charging |
| `CHECK_AWAKE_SECONDS` | `60` | Parked and awake |
| `CHECK_ASLEEP_SECONDS` | `180` | Parked and asleep |
| `TRIP_STOP_SECONDS` | `150` | A stop longer than this starts a new trip |
| `SENTRY_CHECK_MINUTES` | `15` | How often to look for new Sentry events (`0` = never) |
| `KEEP_DETAIL_DAYS` | `730` | How long to keep detailed readings (trips, sessions and daily records are kept forever) |

Values outside a sensible range are moved to the nearest allowed value, and values that
can't be read are ignored with a note in the log.

## Your data and privacy

- A Lucid password typed on the page is kept in `account.json` in the data folder, readable
  only by the app, and is never sent back to the browser. (A password in `.env` stays
  there.) Gravitas keeps its Lucid session in memory and never writes it to disk.
- A page password set on the page is stored as a salted hash, not as the password.
- The latest reply of each read-only call is kept in `raw/` in the data folder, for the Car page's
  raw view (and the API watcher). The sign-in reply is never kept, because it holds your session
  tokens, and the Car page hides Sentry photo links.
- The page refuses changes that come from other websites open in your browser.
- History is kept in `gravitas.db` (SQLite) in the data folder. Back up that folder to
  keep it, and keep the backup private, since `account.json` is in it too.
- What leaves your network:
  - Lucid's servers, which the Lucid app also uses.
  - ntfy, only if you set up alerts. You can use your own ntfy server.
  - OpenStreetMap, which receives the start and end points of trips to name places.
    You can turn this off in Settings.
  - The browser loads the map tiles (OpenStreetMap, or CARTO with a key), fonts (Google Fonts)
    and the map library (jsDelivr).
- If more than one person can reach the page, turn on the page password: without it,
  anyone on your network can see where the car is and change the settings.

## Watching Lucid's API for changes (for maintainers)

Lucid's API is unofficial and can change without notice. Two things help keep up:

- **Dependabot** opens a pull request whenever python-lucidmotors (or another dependency)
  has a new version, and the tests run on it.
- **The API watcher** (`apiwatch/`) is a separate small program in the same image. It has no
  Lucid sign-in of its own: it reads the latest reply of each read-only call that Gravitas
  saves in `raw/` in its data folder, and keeps only the *shape* of the replies (field numbers,
  names and types, never values). After a learning week it reports fields python-lucidmotors
  doesn't know, fields Lucid starts or stops sending, unknown enum values, type changes and calls
  that keep failing, on its own page and, with a GitHub token, as issues labelled `lucid-api`.

Gravitas itself doesn't run the watcher. To run it next to Gravitas (1.3.0 or newer):

```yaml
services:
  gravitas-apiwatch:
    image: ghcr.io/derekdd23/gravitas:latest
    container_name: gravitas-apiwatch
    command: ["python", "-m", "apiwatch"]
    restart: unless-stopped
    ports:
      - "8791:8790"
    labels:
      - com.centurylinklabs.watchtower.enable=true
    volumes:
      - ./apiwatch-data:/data
      - ./data:/gravitas:ro          # Gravitas's data folder, read-only: the watcher reads raw/ there
```

Open `http://<that-computer>:8791` and paste a fine-grained GitHub token (only this
repository, Issues: Read and write) to get issues. Optional variables: `GITHUB_TOKEN`,
`GITHUB_REPO`, `CHECK_MINUTES` (1), `LEARN_DAYS` (7), `GONE_HOURS` (24).

## Development

```
app/            the app: Python, aiohttp and SQLite, with a plain HTML and JavaScript page (no build step)
  main.py       starts everything: the check loop and occasional extra reads
  lucid.py      sign-in, token refresh and the read-only calls to Lucid
  snapshot.py   turns Lucid's data into plain values, including fields the library doesn't name yet
  static/car3d.js  the 3D car, drawn in code with three.js (no model files)
  tracker.py    detects trips and charging sessions, and decides when to alert
  notify.py     ntfy alerts and place names (your saved places first, then OpenStreetMap)
  fields.py     every field of Lucid's replies, labelled and grouped, and the raw view (Car page)
  web.py        the page and its JSON API
  static/       index.html, app.js, app.css
test/           made-up data only
  sample.py     an invented evening: a drive to a store and back, then a home charge
apiwatch/       the API watcher (a separate program, see above)
probe/          the script used to discover what Lucid's API returns
```

Run the tests:

```sh
pip install -r requirements.txt
python test/test_rules.py      # every trip, charging and alert rule
python test/test_lucid.py      # sign-in, refresh and wrong-password handling, against a fake API
python test/test_replay.py     # the sample evening through the whole app
python test/test_settings.py   # .env starting values, page changes, Reset, passwords kept apart and hashed
python test/test_web.py        # signing in from the page, the page password, refusing other websites
python test/test_fields.py     # the Car page: every field labelled, unknown fields decoded, no secrets in raw
python test/test_apiwatch.py   # the API watcher: shapes without values, each kind of change, issues, no sign-in
python probe/test_probe.py     # the probe, offline, with a check that nothing private leaks
```

### Fields Lucid's published definitions don't name

Found with the probe and checked on a real drive and charge:

| Where | Meaning |
|---|---|
| `state` field 31.2 | Range at your recent driving, km |
| `state` field 31.3 | Lucid's rated consumption, Wh/mi (the dashboard range uses this) |
| `state` field 31.4 | The car's running average of your consumption, Wh/mi |
| `state` field 31.5 | Battery power right now, kW (negative while driving, positive while charging) |
| `charging.charge_limit` | Wh still needed to reach the charge limit |
| `gps` field 6 | GPS accuracy, cm |

Other units: speed in km/h, ranges in km, elevation in cm. `charge_session_kwh` is
measured at the charge port, so it includes charging losses.

## License

[MIT](LICENSE)

## Third-party code

`app/static/vendor/three-*.min.js` is a trimmed copy of [three.js](https://threejs.org) (MIT licence), holding only
what the 3D car uses. `tools/vendor-three.sh` rebuilds it: change the version in the import line of
`app/static/car3d.js` and run the script. Leaflet and the fonts load from their CDNs.

The 3D car is a generic shape of its own, coloured and laid out from your car's settings. It is not a copy of Lucid's design,
and the colours are approximate.
