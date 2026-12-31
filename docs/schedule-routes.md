# Scheduled route lookup

The Pi can optionally resolve a received callsign against a locally supplied,
licensed schedule. The included CSV is synthetic and demonstrates two routes for
the same callsign on one date. No live schedule provider is bundled or downloaded.
Acquire data with permission for local storage and display before importing it.

## Try the example

From the repository root:

```sh
python3 pi_enrichment/schedule_routes.py import \
  --csv tests/fixtures/schedule-example.csv --database /tmp/flightwall-schedule.sqlite3 \
  --source synthetic --revision example-1 --license 'synthetic test fixture'
python3 pi_enrichment/schedule_routes.py lookup \
  --database /tmp/flightwall-schedule.sqlite3 UAL123 --at 2026-12-31T15:00:00Z
python3 pi_enrichment/schedule_routes.py lookup \
  --database /tmp/flightwall-schedule.sqlite3 UAL123 --at 2027-01-01T00:00:00Z
```

The first lookup returns KORD→KDEN and the second KORD→KIAH. These dates are
fixed examples. The live feed uses the Pi's current UTC clock, so the sample only
matches during its specified windows. Keep the Pi clock synchronized.

## Import rules

The CSV header must match the example exactly. Use operational ADS-B callsigns,
four-character airport codes, and ISO 8601 timestamps with explicit UTC offsets.
`scheduled_departure` identifies the scheduled departure. `match_from` and
`match_until` define when a receiver observation could plausibly belong to that
flight, including airborne time. The start is inclusive and the end exclusive.
Windows must contain departure and last at most 36 hours. Supply dates and offsets
for overnight flights and daylight-saving changes. Resolve local time zones and
DST ambiguity from the source before import. The importer does not infer them.
Expand recurring schedules to dated rows using the source's operating days and
effective dates. A marketing flight number may differ from the radio callsign.

The importer streams bounded lines into a disk-backed SQLite staging file,
validates it and atomically replaces the destination. Failed imports leave the
previous database intact. Metadata records source, revision, license and input
SHA-256. Keep prior database copies separately if rollback is needed. Use a
persistent path on the Pi for production. Do not modify an active database in
place. Keep the source license and attribution alongside the database.

## Send to the wall

Start the Pi service with the optional database and the actual readsb path:

```sh
python3 pi_enrichment/server.py --schedule-db /path/to/schedule.sqlite3 \
  --aircraft-path /path/to/aircraft.json --port 8080
curl --fail http://127.0.0.1:8080/v1/flights
```

`FLIGHTWALL_SCHEDULE_DB` can also specify the path. Docker images include the
resolver; mount the database read-only and set this variable to its container path.
An exact case-insensitive callsign match within the window adds `scheduled_route`
with origin, destination, source, revision and `flight_instance_verified=false`.
The flat `origin` and `destination` fields also carry the scheduled pair. The
ESP32 alternates its vertical-speed line with `SCH origin>destination` when a
schedule match exists. This is a scheduled route, with no live diversion check.
Overlapping windows with different routes yield no match. Missing, invalid or
unreadable databases and unknown callsigns leave telemetry intact. The existing
VRS diagnostic reference API remains separate and unchanged.

Check with `python3 -B -m unittest discover -s pi_enrichment -p 'test_*.py' -v`.
Physical display and BLE operation require a separate board test.
