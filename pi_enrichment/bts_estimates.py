"""Conservative estimates from dated BTS history. Never claims live verification."""
from collections import defaultdict
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from route_reference import read_small_json

CALLSIGN = re.compile(r"([A-Z]{3})([0-9]{1,4})")
GENERATION = re.compile(r"[a-f0-9]{32}")


def open_generation(root, manifest, stack):
    generation = manifest.get("generation", "")
    if manifest.get("schema_version") != 2 or not GENERATION.fullmatch(generation):
        return None
    path = (root / generation / "data.sqlite3").resolve()
    conn = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    stack.callback(conn.close)
    conn.execute("PRAGMA cache_size=-1024")
    conn.execute("PRAGMA mmap_size=0")
    return conn


def local_departure(day, hhmm, zone):
    if not re.fullmatch(r"\d{1,4}", hhmm):
        return None
    value = int(hhmm)
    hour, minute = divmod(value, 100)
    if hour == 24 and minute == 0:
        day += timedelta(days=1)
        hour = 0
    if hour > 23 or minute > 59:
        return None
    naive = datetime.combine(day, time(hour, minute))
    first = naive.replace(tzinfo=zone, fold=0)
    second = naive.replace(tzinfo=zone, fold=1)
    # Reject ambiguous and nonexistent local times at DST transitions.
    if first.utcoffset() != second.utcoffset():
        return None
    utc = first.astimezone(timezone.utc)
    if utc.astimezone(zone).replace(tzinfo=None) != naive:
        return None
    return utc


class BtsEstimator:
    def __init__(self, root, routes, now):
        self.stack = ExitStack()
        self.history = []
        self.zones = None
        self.zone_cache = {}
        self.routes = routes
        self.now = datetime.fromtimestamp(now, timezone.utc)
        self.root = Path(root) if root else None
        if not self.root or not routes or not routes.conn:
            return
        try:
            zone_root = self.root / "airportzones"
            self.zones = open_generation(zone_root, read_small_json(zone_root / "active.json"), self.stack)
            if not self.zones:
                return
            history_root = self.root / "bts"
            # BTS publication lags. Inspect at most six monthly generations.
            for offset in range(1, 7):
                year, month = divmod(self.now.year * 12 + self.now.month - 1 - offset, 12)
                key = f"{year:04d}-{month + 1:02d}"
                try:
                    manifest = read_small_json(history_root / (key + ".json"))
                    if manifest.get("month") != key:
                        continue
                    conn = open_generation(history_root, manifest, self.stack)
                    if conn:
                        self.history.append((key, conn))
                except (OSError, ValueError, sqlite3.Error):
                    continue
        except (OSError, ValueError, sqlite3.Error):
            self.zones = None

    def close(self):
        self.stack.close()

    def zone_for(self, origin):
        if origin in self.zone_cache:
            return self.zone_cache[origin]
        rows = self.zones.execute("SELECT DISTINCT timezone FROM zones WHERE iata=? LIMIT 2", (origin,)).fetchall()
        zone = None
        try:
            if len(rows) == 1:
                zone = ZoneInfo(rows[0][0])
        except (ValueError, ZoneInfoNotFoundError):
            pass
        if len(self.zone_cache) < 256:
            self.zone_cache[origin] = zone
        return zone

    def resolve(self, callsign):
        if not self.zones or not self.history or not self.routes or not self.routes.conn or not isinstance(callsign, str):
            return None
        match = CALLSIGN.fullmatch(callsign.strip().upper())
        if not match:
            return None
        prefix, number = match.groups()
        try:
            # Only use an unambiguous ICAO-to-IATA mapping from VRS.
            carriers = self.routes.conn.execute(
                "SELECT iata FROM airlines WHERE icao=? AND iata IS NOT NULL LIMIT 2", (prefix,)).fetchall()
            if len(carriers) != 1 or not re.fullmatch(r"[A-Z0-9]{2}", carriers[0][0]):
                return None
            carrier = carriers[0][0]
            # Refuse an IATA code shared by multiple VRS airlines.
            aliases = self.routes.conn.execute("SELECT code FROM airlines WHERE iata=? LIMIT 2", (carrier,)).fetchall()
            if len(aliases) != 1:
                return None
            number = str(int(number))
            numbers = sorted({number.zfill(n) for n in range(len(number), 5)})
            placeholders = ",".join("?" for _ in numbers)
            votes = defaultdict(set)
            for month, conn in self.history:
                rows = conn.execute(f"""SELECT flight_date,origin_iata,destination_iata,
                    scheduled_departure_local,scheduled_minutes FROM flights
                    WHERE carrier=? AND flight_number IN ({placeholders})
                    AND cancelled=0 AND diverted=0 AND scheduled_minutes IS NOT NULL LIMIT 257""",
                    (carrier, *numbers)).fetchall()
                if len(rows) > 256:
                    return None
                for day_text, origin, destination, hhmm, duration in rows:
                    if not re.fullmatch(r"[A-Z0-9]{3}", origin or "") or not re.fullmatch(r"[A-Z0-9]{3}", destination or ""):
                        continue
                    if origin == destination or not 0 < duration <= 1200:
                        continue
                    try:
                        historical_day = date.fromisoformat(day_text)
                    except ValueError:
                        continue
                    age = (self.now.date() - historical_day).days
                    if not 1 <= age <= 180:
                        continue
                    zone = self.zone_for(origin)
                    if zone is None:
                        continue
                    local_today = self.now.astimezone(zone).date()
                    for candidate_day in (local_today, local_today - timedelta(days=1)):
                        if candidate_day.weekday() != historical_day.weekday():
                            continue
                        departure = local_departure(candidate_day, hhmm, zone)
                        if departure and departure - timedelta(minutes=45) <= self.now <= departure + timedelta(minutes=duration + 45):
                            votes[(origin, destination)].add((month, day_text))
            ranked = sorted(votes.items(), key=lambda item: len(item[1]), reverse=True)
            if not ranked:
                return None
            pair, samples = ranked[0]
            total = sum(len(days) for _, days in ranked)
            if len(samples) < 3 or len(samples) * 4 < total * 3:
                return None
            return {"kind": "bts_estimate", "origin": pair[0], "destination": pair[1],
                    "source": "US DOT BTS on-time history", "historical_samples": len(samples),
                    "flight_instance_verified": False}
        except (sqlite3.Error, ValueError, OverflowError, TypeError):
            return None
