# Dataset maintenance workers

Workers run separately from the API. Flight operation does not download data or
wait for maintenance. Install only the timers appropriate to your deployment.
The home-project defaults use free public data. No paid subscriptions, API keys
or commercial data APIs are required.

| Worker | Source and purpose | Default schedule |
| --- | --- | --- |
| FAA | Existing FAA registry importer for aircraft metadata | Existing 6-hour timer |
| VRS | [CC0 standing data](https://github.com/vradarserver/standing-data) for callsign reference routes, without dates | Weekly, opt-in |
| OurAirports | [Public-domain airport data](https://ourairports.com/data/) for airport names, codes and coordinates | Weekly, opt-in |
| Airport time zones | [airportsdata](https://github.com/mborsetti/airportsdata), MIT, for IATA-to-IANA time zones | Weekly, opt-in |
| BTS | [Reporting Carrier On-Time Performance](https://transtats.bts.gov/TableInfo.asp?gnoyr_VQ=FGJ) for historical US domestic flights and scheduled local departure times | Weekly check for missing months, opt-in |
| Scheduled routes | Optional free, publicly available HTTPS CSV in the [schedule format](schedule-routes.md) | Daily, opt-in |

BTS is retrospective and does not provide today's global schedules. The optional
[BTS estimator](bts-estimates.md) uses its historical patterns to produce
unverified estimates. OurAirports remains a separate airport database. VRS
supplies airline code mappings and reference routes. None verifies a diversion.

## Run manually

From the repository root, choose a persistent directory owned by the service user.

```sh
python3 pi_enrichment/dataset_worker.py ourairports --data-dir /path/to/datasets
python3 pi_enrichment/dataset_worker.py airportzones --data-dir /path/to/datasets
python3 pi_enrichment/dataset_worker.py bts --data-dir /path/to/datasets --month 2026-07
python3 pi_enrichment/route_sync.py --data-dir /path/to/routes --revision latest --scope BAW,UAL
```

Without `--month`, BTS selects the month two months before the current UTC month.
Use `--backfill-months 6 --missing-only` to populate the estimator's history.
Publication may lag; retry with an explicitly available month if needed. VRS
`latest` resolves the GitHub commit and imports that immutable revision only when
the revision or scope changes. Use a full 40-character commit hash to pin it.
The latest check uses public Git access and requires the `git` command. It does
not call the GitHub REST API or require a token.
Use `--scope all` only if worldwide storage is intended.

For a freely available schedule CSV with explicit dated offset-aware windows, run

```sh
python3 pi_enrichment/schedule_sync.py --url https://example.org/schedule.csv \
  --database /path/to/schedule.sqlite3 --source provider-name --license license-name
```

Replace the example URL and labels with a free source that permits local storage
and display. URLs must be
public HTTPS without credentials, query strings or fragments. No global
current-schedule provider is bundled. Leave this timer disabled if no suitable
free source is available. The worker does not invent schedules from
historical BTS records. Point the API's `FLIGHTWALL_SCHEDULE_DB` to the resulting
file to send matching routes to the wall.

## Storage and failure behavior

OurAirports and BTS publish immutable generation directories under the dataset
root and an `active.json` manifest pointing to the generation. BTS also writes
one manifest per reporting month. Each manifest
records the source URL, retrieval time, input SHA-256 and row count. VRS uses its
existing generation and rollback mechanism. Schedule sync atomically replaces
the database and retains a `.previous` hard link. Failed downloads or imports
leave the active data in place. Keep source attribution and licenses with
redistributed data.

Downloads stream to disk, with a 256 MiB download limit and a 2 GiB expanded BTS
limit. CSV records and ZIP directory metadata are bounded. Schedule imports use
the existing bounded SQLite importer. Dataset generations are retained for
inspection; monitor disk space and remove old generations only after checking
active references and stopping maintenance/readers. The FAA importer retains
its existing behavior and is separate from these workers.

## Systemd setup on the Pi

The templates assume `/opt/theflightwall`, user `pi` and writable
`/var/lib/flightwall`. Adapt those values to the actual installation. Create
the service-owned state directories and install only the desired service/timer
pairs from `pi_enrichment/systemd/`. These steps require Pi administrator access.

The routes service requires `/etc/flightwall/routes.env` with values such as

```text
ROUTE_REVISION=latest
ROUTE_SCOPE=BAW,UAL
```

The schedule service requires `/etc/flightwall/schedule.env` with
`SCHEDULE_URL`, `SCHEDULE_SOURCE` and `SCHEDULE_LICENSE`. Configure these only
for a free source whose terms permit local storage and display. Set
`FLIGHTWALL_SCHEDULE_DB=/var/lib/flightwall/schedules/schedule.sqlite3` in the
API service environment using a systemd override. The API also needs
`--route-data-dir /var/lib/flightwall/routes` if using that VRS location.

After installing and adapting the units, reload systemd and enable the selected
timers, for example

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now flightwall-airports-sync.timer
sudo systemctl enable --now flightwall-routes-sync.timer
systemctl list-timers 'flightwall-*'
journalctl -u flightwall-airports-sync.service -n 50
```

BTS and schedule timers are optional. Run a service manually with
`sudo systemctl start NAME.service` and inspect its journal. A successful timer
registration does not prove a successful download. Never place credentials in
these environment files or URLs.
