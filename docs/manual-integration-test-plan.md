# Manual integration test plan

## Scope and preparation

Test the current local prototype first, then repeat display checks as the Product
Owner revises the screens. The implemented device endpoint is Pi `/v1/flights`.
The canonical `/v2/flights` contract remains a migration target. The Docker
simulator on port 8090 exercises enrichment and a JSON card, and does not run
the ESP32 or prove its HTTP connection.

Record the commit, local changes, PlatformIO version, board and test date. Keep
Wi-Fi passwords and BLE secrets out of screenshots, collections and logs. Use the
bundled synthetic fixture stack first. Run from the repository root and ensure
ports 8080 and 8090 are free.

```sh
git status --short --branch
docker info
docker compose version
docker compose -f docker-compose.yml -f docker/compose.test.yml up --build -d --wait
docker compose -f docker-compose.yml -f docker/compose.test.yml ps
python3 docker/smoke_test.py
```

## 1. Docker and API checks

| Check | Action | Pass criteria |
| --- | --- | --- |
| Services | Inspect Compose status and logs. | Both services healthy, no restart loop or unexpected download. |
| Registry | Open `http://localhost:8080/health`, `/v1/meta`, `/v1/aircraft/a1b2c3` and `/v1/aircraft/FFFFFF` in Postman. | Health ready, three fixture rows, known record matches fixture, unknown has `found=false`. |
| Simulator | Open `http://localhost:8090/v1/flights` and `/v1/display/current`. | Three enriched records; first card shows `UAL123`, `TEST UNITED`, `A1B2C3:737-800`. |
| Repeatability | Restart the test services and repeat the checks. | Same fixture results after readiness. |

The local collection at `firmware/FlightWall-Local-Docker.postman_collection.json`
can be imported into Postman. Check its URLs against the running ports before
using it. Save results without credentials. The fixture stack does not by itself
provide a readsb snapshot to the Pi flight endpoint.

## 2. Pi flight API and receiver behavior

Use a separate local API process with a temporary receiver JSON file, or the
confirmed readsb file on the existing Pi. The server accepts `--aircraft-path`.
Use an unused port if Docker is running. For a file replay, supply readsb-shaped
JSON with a current Unix `now`, an `aircraft` array and per-aircraft `hex`, `lat`,
`lon`, `seen` and `seen_pos`. Refresh `now` for live cases and allow the one-second
cache to expire between changes. See [the prototype contract](local-flight-api.md).

```sh
python3 pi_enrichment/server.py --aircraft-path /path/to/test-aircraft.json --port 8081
curl --fail http://127.0.0.1:8081/v1/flights
```

| Input | Expected result |
| --- | --- |
| Fresh positioned aircraft | HTTP 200, version 1, `receiver_status=ok`, matching hex and telemetry. |
| Missing callsign or reference data | Aircraft remains eligible with null optional fields. |
| Ground altitude and missing speeds | Ground state preserved; unavailable numeric values remain null. |
| Fresh empty array | `ok` with an empty flights array. |
| Missing or malformed file | `unavailable`, no flights. |
| Old or future snapshot | `stale`, no flights. |
| Stale position or message | Aircraft omitted even if HTTP responds successfully. |
| More than eight eligible records | At most eight returned; prototype preserves receiver order. |

Inspect response headers for Content-Length and compare raw JSON with the device
view. Record actual results and discrepancies. For real readsb, discover the
service path and coordinates first, confirm its `now` advances, and compare a
sample against the source. Do not start a second decoder or alter SDR ownership.

## 3. ESP32 integration

Build both environments without uploading first. The Wokwi environment is a
display mock and cannot establish live HTTP or BLE behavior.

```sh
cd firmware
pio run -e esp32dev
pio run -e wokwi
```

For a separately authorized hardware session, configure the board with the test
LAN host and port using the available provisioning path or local untracked build
configuration. Verify the host is reachable from the device network and that the
API listens on the intended LAN interface. Flash only with explicit authorization.

| Check | Action | Pass criteria |
| --- | --- | --- |
| Live path | Point the board at the test API and compare a known hex and values. | Correct card appears, nullable fields are readable, no cloud lookup. |
| Failure states | Stop API, disconnect Wi-Fi, then restore each. | Distinct connection messages and recovery without reboot. |
| Receiver states | Replay empty, stale, malformed and partial inputs. | Empty sky and stale/unavailable states match available prototype behavior. Record gaps. |
| Provisioning | If implemented on the tested build, change host/port and Wi-Fi over BLE, reboot, then try invalid settings. | Settings persist, invalid changes recover, secrets are never displayed. Real board required. |
| Display | Compare the selected card against the current gallery and inspect tile corners, colors and long text. | Readable output and correct mapping; log deviations for the next screen revision. |

## 4. Screen review and regression

Have the Product Owner review [the gallery](screens/review.html) and record
approved changes with screen IDs. Recheck shared fixture mappings, unknown values,
route evidence labels and receiver states after each change. Run the existing
screen checks from [CONTRIBUTING.md](../CONTRIBUTING.md). Gallery checks do not
prove physical LED mapping. Destination-only and inferred-departure concepts
remain deferred in the current contract.

## 5. Exit and cleanup

Record pass, fail or blocked for each check, with the build, observed result and
redacted evidence. Track canonical v2, full enrichment, physical BLE, approved
logos and offline/24-hour acceptance separately until implemented and tested.
Stop only the test services, retaining the fixture volume:

```sh
docker compose -f docker-compose.yml -f docker/compose.test.yml down
```

Stop the temporary API process and remove only the temporary replay files you
created. Do not run `down -v` unless deleting test data is intended.
