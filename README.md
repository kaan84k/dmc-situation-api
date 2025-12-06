# DMC Situation-Report Discovery

Story 1.1 – discovery logic for Disaster Management Centre (Sri Lanka) situation-report PDFs.

## Architecture (high level)
```
Poller (APS) --> Discovery (HTML) --> Ingest Log (SQLite/PG)
                        |--> Download PDFs (async) --> Archive (local/S3)
                        |--> Text Extract (pdfplumber) --> Classify (regex/ML)
                        |--> Parse (weather/landslide/water) --> Store (PG JSON)
API (FastAPI) --> Upload / URL ingest / Latest endpoints / Health
CI/CD --> Lint/Test/Coverage | GHCR build/publish | Staging/Prod deploy
```

### Ingestion sequence
```
Scheduler (15m) -> discover_reports(category) -> list_unseen(ingest_log)
  -> mark new PDFs as discovered
  -> run_downloads (async download with checksum/PDF validation)
  -> archive_pdf (local/S3) -> extract_pdf (pdfplumber)
  -> classify_text (regex / optional ML) -> parse_* (weather/landslide/water)
  -> upsert_report (Postgres JSON) + update ingest_log status
API path: upload/url ingest -> same extract/classify/parse -> returns JSON
```

## Local development
- Prereq: Python 3.11+, git, make sure `.venv` active.
- Install: `pip install -r requirements.txt`
- Run API: `uvicorn app.api_server:app --reload --port 8000`
- Run scheduler: `python scripts/scheduler_worker.py`
- Tests: `pytest --maxfail=1 --disable-warnings --cov=app`
- Lint: `black --check app scripts && ruff check app scripts && isort --check-only app scripts`

## CLI samples
- Discover + dedup into ingest log: `python scripts/run_discovery.py --db-path ingest_log.db`
- Download new PDFs: `python scripts/run_downloads.py --db-path ingest_log.db --filter-status discovered --dest-dir downloads`
- Extract text/tables: `python app/pdf_text_extractor.py downloads/<file>.pdf --print-tables > /tmp/extracted.txt`
- Classify text: `python app/pdf_classifier.py /tmp/extracted.txt`

## API usage
- Start: `uvicorn app.api_server:app --host 0.0.0.0 --port 8000`
- Health: `curl http://localhost:8000/health`
- Upload ingest: `curl -X POST http://localhost:8000/ingest/upload -F "file=@downloads/<file>.pdf" | jq .`
- URL ingest: `curl -X POST http://localhost:8000/ingest/from-url -H "Content-Type: application/json" -d '{"url":"https://...pdf"}' | jq .`
- Latest reports: `curl http://localhost:8000/reports/weather/latest?limit=1 | jq .`
- Docs: Swagger UI at `/docs`, Redoc at `/redoc` (with schema examples).
- API keys (production): set env `API_KEYS` to comma-separated tokens and send `X-API-Key` header; `/health` remains open.

## Deployment guide
- Build image locally: `docker build -t dmc-api .` then `docker run -p 8000:8000 dmc-api`.
- GHCR staging: push to `main` triggers `.github/workflows/deploy-staging.yml`, deploying `ghcr.io/<owner>/dmc-api:staging` via SSH + docker compose.
- GHCR production: tag `v*.*.*` triggers `.github/workflows/deploy-prod.yml`, building/pushing tagged + `latest` images and deploying via SSH + docker compose.
- Healthcheck: `/health` for LB probes; Dockerfile defines HEALTHCHECK.

## Secrets management (Story 6.1)
- Store sensitive values in GitHub Secrets; never commit secrets.
- Recommended secrets:
  - `SECRET_DMC_API_KEY` (future use for authenticated sources).
  - `SERVER_SSH_KEY` / `STAGING_SSH_KEY` / `PROD_SSH_KEY` for deployments.
  - `DB_CREDENTIALS` or `DATABASE_URL` for Postgres.
  - `GHCR_USER` / `GHCR_TOKEN` for image pulls on remote hosts.
  - Webhooks: `SCRAPE_WEBHOOK_URL` for failure alerts.

## Developer quickstart (Story 5.2)
- One-command setup: `scripts/bootstrap.sh` (creates venv, installs deps, exports defaults).
- Override envs as needed before running services.

## Target pages and selectors
- Base domain: `https://www.dmc.gov.lk`
- Listing endpoint shape: `/index.php?option=com_dmcreports&view=reports&Itemid=<item_id>&report_type_id=<type_id>&lang=en`
- Categories:
  - Situation Reports: `report_type_id=1`, `Itemid=273`
  - Weather Reports: `report_type_id=2`, `Itemid=274`
  - Landslide Warnings: `report_type_id=5`, `Itemid=276`
  - River Water Level & Flood Warnings: `report_type_id=6`, `Itemid=277`
- HTML selectors (consistent across categories):
  - Table: `table.mtable`
  - Rows: `tr.rowdate_*`
  - Cells per row (index order): **Title**, **Date** (`YYYY-MM-DD`), **Time (24h)**, **Download** anchor.
  - PDF link: `td.sandplustd > a[href]` (relative paths under `/images/dmcreports/...`), normalized to absolute with `urljoin`.

## Code
- `dmc_discovery.py` – fetches listings, parses rows, normalizes links, and exposes structured `ReportEntry` objects.
  - Uses only the Python standard library (`urllib`, `html.parser`), so no extra dependencies.
  - Helper `REPORT_CATEGORIES` maps category slugs to the correct `report_type_id`/`Itemid`.
  - `filter_new_reports(...)` can be fed your stored URL set to detect newly published PDFs by URL + timestamp.

## Quick start
```bash
# First page of situation reports
python dmc_discovery.py situation

# Weather reports, second page (limitstart=10)
python dmc_discovery.py weather --limitstart 10
```

Example output (truncated):
```json
[
  {
    "category": "situation",
    "title": "Situation Report",
    "date": "2025-12-05",
    "time_24h": "06:00",
    "pdf_url": "https://www.dmc.gov.lk/images/dmcreports/Situation_Report_at_0600hrs_on_2025__1764898696.pdf",
    "published_at": "2025-12-05T06:00:00"
  }
]
```

## Detecting new PDFs
```python
from dmc_discovery import discover_reports, filter_new_reports

known = {"https://www.dmc.gov.lk/images/dmcreports/Situation_Report_at_0600hrs_on_2025__1764898696.pdf"}
latest = discover_reports("situation")
new_reports = filter_new_reports(latest, known)
```

`new_reports` will contain any fresh PDFs not in your stored URL set; you can combine that with `published_at` to drive alerting.

## Multi-source fallback (Story 1.2)
- `multi_source_scraper.py` implements:
  - Priority-ordered sources (primary DMC + optional Met/NBRO/Irrigation backups).
  - Exponential backoff retries per source.
  - Failure logging and pluggable `alert_hook`.
- Usage with defaults (DMC only):
```bash
python multi_source_scraper.py
```
- Usage with backups (generic PDF scrapes):
```python
from multi_source_scraper import MultiSourceScraper, default_sources, alert_logger

sources = default_sources(
    met_backup_url="https://example.met.gov.lk/fallback-page",
    nbro_backup_url="https://example.nbro.gov.lk/fallback-page",
    irrigation_backup_url="https://example.irrigation.gov.lk/fallback-page",
)
scraper = MultiSourceScraper(sources, alert_hook=alert_logger)
src_name, entries = scraper.fetch_reports("situation")
```
- To integrate alerting, swap `alert_logger` with your notifier (e.g., Slack webhook).

## Change-log storage (Story 1.3)
- `ingest_log.py` provides a SQLite change-log with dedup enforced at DB level.
- Schema (`pdf_ingest_log`): `pdf_url` (PRIMARY KEY), `checksum`, `ingest_status`, `created_at`, `updated_at`.
- Usage:
```python
from ingest_log import init_db, upsert_pdf, list_unseen, get_status

init_db()  # creates ingest_log.db with table + trigger
upsert_pdf("https://.../report.pdf", checksum="abc123", ingest_status="downloaded")
print(get_status("https://.../report.pdf"))  # -> ('downloaded', 'abc123')
urls_to_fetch = list_unseen(["https://.../report.pdf", "https://.../new.pdf"])
```
- Set `DEFAULT_DB_PATH` or pass `db_path` args to point at Postgres via a separate adapter (see next steps).

## High-reliability downloads (Story 2.1)
- `pdf_downloader.py` uses async HTTP (aiohttp) with 30s timeout, 3 retries, PDF MIME/signature validation, and SHA256 checksum.
- `run_downloads.py` pulls URLs from the ingest log (default status `discovered`), downloads to `downloads/`, and updates status to `downloaded` (or `failed` on error).
- Setup: `pip install aiohttp` (if not already available).
- Examples:
  - Download newly discovered PDFs:  
    `python run_downloads.py --db-path ingest_log.db --filter-status discovered --dest-dir downloads`
  - Limit to 5 and use higher concurrency:  
    `python run_downloads.py --limit 5 --concurrency 8`
  - Low-level helper:  
    ```python
    import asyncio
    from pdf_downloader import download_pdf
    res = asyncio.run(download_pdf("https://www.dmc.gov.lk/images/dmcreports/Situation_Report.pdf"))
    print(res.status, res.checksum, res.path, res.error)
    ```

## Text extraction (Story 2.2)
- `pdf_text_extractor.py` (requires `pdfplumber`) extracts normalized text and tables.
- Heuristics: counts repeated first/last lines across pages to strip headers/footers; collapses whitespace; retains tables for downstream parsing.
- Examples:
  - Extract text only:  
    `python pdf_text_extractor.py path/to/report.pdf`
  - Keep headers/footers or print tables:  
    `python pdf_text_extractor.py path/to/report.pdf --keep-headers --keep-footers --print-tables`

## Classification (Story 3.1)
- `pdf_classifier.py` does regex-based classification into `weather`, `landslide`, or `water_level`.
- Scoring: counts matched signatures per category; best category gets confidence = best_count / total_hits (logged).
- Usage:
  ```bash
  # after extracting text
  python pdf_classifier.py /path/to/extracted.txt
  ```
  Or programmatically:
  ```python
  from pdf_classifier import classify_text
  result = classify_text(text_blob)
  print(result.category, result.confidence, result.counts)
  ```

## Optional ML fallback (Story 3.2)
- `ml_classifier.py` provides a zero-shot classifier using `transformers` (e.g., `facebook/bart-large-mnli`) to classify into `weather`, `landslide`, `water_level`.
- It is optional and non-blocking: if the dependency/model is missing, it returns `skipped=True` with a reason.
- Usage (requires `pip install transformers` and model availability/cache):
  ```bash
  python ml_classifier.py /path/to/extracted.txt --model facebook/bart-large-mnli
  ```
  Programmatic:
  ```python
  from ml_classifier import classify_text_ml
  res = classify_text_ml(text_blob)
  if not res.skipped:
      print(res.category, res.scores)
  ```

## Weather forecast parser (Story 4.1)
- `weather_parser.py` parses normalized text into a Pydantic `WeatherForecast` model:
  - Fields: `issued_at`, `valid_for`, `general_forecast`, `sea_forecast`, `notes`, `raw_text`.
  - Heading heuristics: matches aliases like “Issued at”, “Valid for”, “General Weather Forecast”, “Sea Forecast”, “Remarks/Notes/Outlook”.
  - Use on text extracted via `pdf_text_extractor`.
- Examples:
  - Parse text:  
    `python weather_parser.py /path/to/extracted.txt`
  - Output JSON schema:  
    `python weather_parser.py --print-schema dummy`
  - Programmatic:
    ```python
    from weather_parser import parse_weather_forecast
    model = parse_weather_forecast(text_blob)
    print(model.dict())
    ```

## Landslide early warning parser (Story 4.2)
- `landslide_parser.py` parses normalized text (and optional extracted tables) into a Pydantic `LandslideWarning` model:
  - Fields: `message_id`, `update_number`, `valid_from`, `valid_to`, `districts` (list with level 1/2/3), `special_notes`, `raw_text`.
  - Districts are primarily parsed from tables (columns matching District/DSD/Level).
- Examples:
  - Parse text only:  
    `python landslide_parser.py /path/to/extracted.txt`
  - Output JSON schema:  
    `python landslide_parser.py --print-schema dummy`
  - Programmatic:
    ```python
    from landslide_parser import parse_landslide_warning
    model = parse_landslide_warning(text_blob, tables=table_rows)  # table_rows from pdf_text_extractor
    print(model.dict())
    ```

## Water level & rainfall parser (Story 4.3)
- `water_parser.py` parses tables into `WaterReport`:
  - Water levels: basin, station, alert/minor/major levels, observed level/time.
  - Rainfall: station, basin, rainfall_mm, observed_at.
  - Handles missing fields gracefully (nullable).
- Examples:
  - Parse with tables:  
    ```python
    from water_parser import parse_water_report
    report = parse_water_report(text_blob, tables=table_rows)  # table_rows from pdf_text_extractor
    print(report.dict())
    ```
  - Print JSON schema:  
    `python water_parser.py --print-schema dummy`

## Upload API (Story 5.1)
- `api_server.py` exposes `/ingest/upload` (FastAPI). Upload a PDF to run extract → classify → parse and get structured JSON.
- Dependencies: `fastapi`, `uvicorn` (plus existing pdfplumber/pydantic stack).
- Run server:
  ```bash
  uvicorn api_server:app --reload
  ```
- Test upload (replace `sample.pdf`):
  ```bash
  curl -X POST "http://localhost:8000/ingest/upload" \
    -F "file=@sample.pdf" \
    | jq .
  ```

## Ingest by URL (Story 5.2)
- `/ingest/from-url` accepts a PDF URL, downloads with timeout/retries, validates PDF, extracts, classifies, and parses to JSON.
- Example:
  ```bash
  curl -X POST "http://localhost:8000/ingest/from-url" \
    -H "Content-Type: application/json" \
    -d '{"url":"https://www.dmc.gov.lk/images/dmcreports/Situation_Report_at_0600hrs_on_2025__1764898696.pdf"}' \
    | jq .
  ```

## Latest report endpoints (Story 5.3)
- `/reports/weather/latest`, `/reports/landslide/latest`, `/reports/water-level/latest` return the most recent listings (default 1, configurable via `?limit=`).
- Example:  
  `curl "http://localhost:8000/reports/weather/latest?limit=3" | jq .`

## Scheduled scraper worker (Story 6.1)
- `scheduler_worker.py` uses APScheduler to poll all categories every 15 minutes and log new PDFs into `ingest_log` with status `discovered`.
- Dependencies: `apscheduler`.
- Run:
  ```bash
  python scheduler_worker.py
  ```
- Behavior: logs per-category new counts; handles exceptions gracefully without stopping the scheduler.

## Failure notifications (Story 6.2)
- `notifier.py` provides webhook notifications (Slack/Discord compatible).
- `scheduler_worker.py` will send exceptions to `SCRAPE_WEBHOOK_URL` if set.
- Env:
  ```bash
  export SCRAPE_WEBHOOK_URL="https://hooks.slack.com/services/XXX/YYY/ZZZ"
  python scheduler_worker.py
  ```
- Payload includes error message + stacktrace and category context.

## Postgres storage layer (Story 7.1)
- `storage.py` defines SQLAlchemy models for parsed reports (`reports` table) with JSON payload storage.
- Indices: issue_date, report_type, and composite (report_type, issue_date); source_url is unique.
- Config: set `DATABASE_URL` (e.g., `postgresql+psycopg2://user:pass@host:5432/dbname`); defaults to `sqlite:///dmc_reports.db`.
- Initialize:
  ```bash
  python - <<'PY'
  from storage import init_db
  init_db()
  print("DB ready")
  PY
  ```
- Upsert example:
  ```python
  from storage import get_session, init_db, upsert_report
  from datetime import date

  eng = init_db()
  session = get_session(eng)
  upsert_report(
      session,
      report_type="weather",
      source_url="https://www.dmc.gov.lk/example.pdf",
      payload={"foo": "bar"},
      title="Weather Forecast",
      issue_date_val=date.today(),
    )
    session.commit()
    session.close()
  ```

## Raw PDF archival (Story 7.2)
- `storage_raw.py` archives PDFs to local filesystem (default `archive/`) or S3-compatible storage.
- `storage.ReportRecord` now stores `raw_uri` to link parsed JSON to the archived PDF.
- Usage:
  ```python
  from storage_raw import archive_pdf
  uri = archive_pdf(content_bytes, key="reports/2025/12/report.pdf", use_s3=False)  # returns local path
  # with S3:
  # uri = archive_pdf(content_bytes, key="reports/2025/12/report.pdf", use_s3=True, bucket="my-bucket")
  ```

## Logging, metrics, dashboards (Story 8.1)
- `logging_utils.py` configures structured logging via loguru (stdout).
- `metrics.py` tracks in-memory counters; API and scheduler increment success/fail counters (e.g., `ingest.api.success.weather`, `ingest.fail.landslide`).
- Extendable to Prometheus/StatsD; current snapshot exposed via internal calls (logged in scheduler).

## Health check (Story 8.2)
- `/health` returns `{"status": "ok"}` for load balancer probes.

## Branch protection & CI (Story 1.2)
- CI workflow: `.github/workflows/ci.yml` runs on PRs to `main` (checkout, install deps, py_compile lint, placeholder tests).
- Recommended branch protection for `main` (configure in repo settings):
  - Require pull request reviews: minimum 1 approval.
  - Require status checks to pass before merging: enable `CI / lint-and-test`.
  - Require branches up to date before merge.

## Coverage (Story 2.3)
- CI generates `coverage.xml` via pytest-cov and uploads as an artifact; add Codecov or similar if you want hosted badges.
- Example badge (Codecov):  
  `![Coverage](https://codecov.io/gh/<org>/<repo>/branch/main/graph/badge.svg)`

## Docker (Story 3.1)
- Multistage Dockerfile: builder installs deps, runtime is python:3.11-slim with non-root `appuser`.
- Healthcheck hits `/health` on port 8000.
- Default CMD: `uvicorn app.api_server:app --host 0.0.0.0 --port 8000`

## GHCR publishing (Story 3.2)
- `.github/workflows/publish.yml` builds and pushes images to GHCR on tag pushes (`v*`).
- Tags: `ghcr.io/<owner>/dmc-api:<tag>` and `ghcr.io/<owner>/dmc-api:latest`.
- Requires GHCR permissions (uses `GITHUB_TOKEN` by default).

## Semantic versioning (Story 3.3)
- Conventional commits recommended.
- `.github/workflows/release.yml` runs python-semantic-release on pushes to `main`, bumping version, updating `CHANGELOG.md`, tagging (`v{version}`), and creating GitHub releases.
- Version source: `pyproject.toml` managed by semantic-release; changelog in `CHANGELOG.md`.

## Staging deployment (Story 4.2)
- `.github/workflows/deploy-staging.yml` builds and pushes `ghcr.io/<owner>/dmc-api:staging` on push to `main`, then SSHes to the staging host to pull and `docker compose up -d` using `docker-compose.staging.yml`.
- Requires secrets: `STAGING_SSH_KEY`, `STAGING_USER`, `STAGING_HOST`, `STAGING_PATH` (remote path to compose file), `GHCR_USER`, `GHCR_TOKEN` (for pull).
- Zero-downtime via Docker restart (`up -d` pulls new image); healthcheck is in the Dockerfile.

## Production deployment (Story 4.3)
- `.github/workflows/deploy-prod.yml` triggers on tags `v*.*.*`: builds/pushes GHCR images with the tag and `latest`, then SSH deploys using `docker-compose.prod.yml`.
- Secrets: `PROD_SSH_KEY`, `PROD_USER`, `PROD_HOST`, `PROD_PATH`, `GHCR_USER`, `GHCR_TOKEN`.
- Uses `docker compose up -d` (pulls new image) with healthcheck for liveness; adjust compose for envs as needed.
