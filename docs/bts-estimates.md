# BTS historical route estimates

FlightWall can estimate a US domestic route from free BTS historical records.
The wall labels these routes `EST`. The estimate does not verify today's flight,
and international flights and missing carriers generally have no match.

## Setup

Run maintenance from the repository root on a machine with internet access.
Use a persistent directory on the Pi in place of the example path.

```sh
python3 pi_enrichment/dataset_worker.py airportzones --data-dir /var/lib/flightwall/datasets
python3 pi_enrichment/dataset_worker.py bts --data-dir /var/lib/flightwall/datasets --backfill-months 6 --missing-only
python3 pi_enrichment/route_sync.py --data-dir /var/lib/flightwall/routes --revision latest --scope all
python3 pi_enrichment/server.py --aircraft-path /path/to/aircraft.json \
  --route-data-dir /var/lib/flightwall/routes --bts-estimates-dir /var/lib/flightwall/datasets
```

The first backfill downloads up to six monthly BTS archives and needs disk space
for the SQLite databases. BTS publication can lag the default two-month delay.
If a month is unavailable, retry later or import an available month explicitly
with `bts --month YYYY-MM`. The optional systemd BTS timer checks for missing
months weekly. Install the airportzones and routes timers too. Set
`FLIGHTWALL_BTS_ESTIMATES_DIR` in the API service environment to enable estimates.
Use the same dataset and route directories for the workers and API.

The timezone dataset comes from [airportsdata](https://github.com/mborsetti/airportsdata)
under MIT terms. Its notice is retained with the downloaded generation. BTS data
comes from [US DOT](https://transtats.bts.gov/TableInfo.asp?gnoyr_VQ=FGJ).
No paid API or account is required. Install system IANA timezone data on the Pi.

## Matching rules

The resolver maps an exact ICAO callsign prefix to an unambiguous VRS IATA
carrier code, then matches the numeric flight number in BTS. Alphanumeric
operational suffixes and ambiguous carrier mappings are skipped. Codeshares
and operating-versus-marketing numbers can still cause misses.

It compares historical scheduled local departure times on the same weekday
with the current observation. The origin airport's IANA timezone converts the
candidate departure to UTC. The window starts 45 minutes before scheduled
departure and ends 45 minutes after scheduled gate-to-gate duration. Overnight
flights are checked against the preceding local date. Ambiguous or nonexistent
DST times are skipped.

Only noncancelled, nondiverted records with a scheduled duration from the last
180 days count. A route needs at least three distinct historical dates and
75% of matching historical votes. Otherwise the result is unknown. A configured
dated schedule match takes precedence. The Pi sends `estimated_route` with
`kind=bts_estimate`, the airport pair, sample count and
`flight_instance_verified=false`. The firmware alternates `EST ORD>DEN` with
vertical speed. The API leaves telemetry intact when evidence is missing.

These thresholds are initial heuristics. Seasonal changes, delays, diversions
and flight-number reuse can make an estimate wrong. Compare estimates against
actual observations before adjusting the thresholds. No live route verification
is performed.
