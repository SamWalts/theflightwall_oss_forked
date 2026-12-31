FROM python:3.12-slim

WORKDIR /app

COPY pi_enrichment/server.py pi_enrichment/faa_pipeline.py pi_enrichment/flight_feed.py pi_enrichment/route_reference.py pi_enrichment/route_pipeline.py pi_enrichment/schedule_routes.py ./
COPY pi_enrichment/dataset_worker.py pi_enrichment/route_sync.py pi_enrichment/schedule_sync.py pi_enrichment/bts_estimates.py ./
COPY pi_enrichment/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh

ENV FAA_DB_PATH=/data/faa_registry.sqlite3 \
    FAA_CSV_PATH=/data/faa_registry.csv \
    FAA_META_PATH=/data/faa_registry_meta.json \
    FLIGHTWALL_PI_HOST=0.0.0.0 \
    FLIGHTWALL_PI_PORT=8080 \
    ROUTE_DATA_DIR=/data/routes \
    RUN_FAA_SYNC_ON_START=true

EXPOSE 8080
VOLUME ["/data"]

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
