"""
FastAPI server exposing /ingest/upload to run the parsing pipeline on a PDF.

Flow:
1) Accept PDF upload (multipart/form-data).
2) Extract text + tables (pdf_text_extractor).
3) Classify text (regex-based).
4) Parse into structured JSON (weather / landslide / water level).
5) Return structured response with classification + parsed payload.

Start: uvicorn api_server:app --reload
"""

import os
import tempfile
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from fastapi import Depends
from fastapi.security import APIKeyHeader

from app.pdf_text_extractor import extract_pdf
from app.pdf_classifier import classify_text
from app.weather_parser import parse_weather_forecast
from app.landslide_parser import parse_landslide_warning
from app.water_parser import parse_water_report
from app.pdf_downloader import download_pdf
from app.dmc_discovery import discover_reports
from app.logging_utils import setup_logging
from app.metrics import inc

app = FastAPI(title="DMC Ingestion API", version="0.1.0")
setup_logging()

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)
API_KEY_ENV = "API_KEYS"  # comma-separated list


class ClassificationPayload(BaseModel):
    category: str
    confidence: float
    counts: Dict[str, int]

    class Config:
        schema_extra = {
            "example": {
                "category": "weather",
                "confidence": 0.95,
                "counts": {"weather": 3, "landslide": 0, "water_level": 0},
            }
        }


class IngestResponse(BaseModel):
    filename: str
    size_bytes: int
    classification: ClassificationPayload
    parser_used: str
    parsed: Dict[str, Any]

    class Config:
        schema_extra = {
            "example": {
                "filename": "Sample_Report.pdf",
                "size_bytes": 123456,
                "classification": {
                    "category": "weather",
                    "confidence": 0.95,
                    "counts": {"weather": 3, "landslide": 0, "water_level": 0},
                },
                "parser_used": "weather",
                "parsed": {
                    "issued_at": "2025-12-05T06:00:00",
                    "valid_for": "Today",
                    "general_forecast": "Showers expected in several areas.",
                    "sea_forecast": "Moderate seas.",
                    "notes": "Be cautious.",
                    "raw_text": "...",
                },
            }
        }


class LatestReport(BaseModel):
    category: str
    title: str
    date: str
    time_24h: str
    pdf_url: str
    published_at: Optional[str]

    class Config:
        schema_extra = {
            "example": {
                "category": "weather",
                "title": "Weather Forecast",
                "date": "2025-12-06",
                "time_24h": "07:50",
                "pdf_url": "https://www.dmc.gov.lk/images/dmcreports/example.pdf",
                "published_at": "2025-12-06T07:50:00",
            }
        }


def _choose_parser(category: str):
    if category == "landslide":
        return "landslide", parse_landslide_warning
    if category == "water_level":
        return "water_level", parse_water_report
    # default to weather
    return "weather", parse_weather_forecast


async def _ingest_pdf_bytes(filename: str, data: bytes) -> IngestResponse:
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(data)
            tmp_path = tmp.name

        extraction = extract_pdf(tmp_path)
        tables: List[List[List[Optional[str]]]] = [t.rows for t in extraction.tables]

        cls = classify_text(extraction.text)
        parser_key, parser_fn = _choose_parser(cls.category)

        if parser_key == "water_level":
            parsed_model = parser_fn(extraction.text, tables=tables)
        elif parser_key == "landslide":
            parsed_model = parser_fn(extraction.text, tables=tables)
        else:
            parsed_model = parser_fn(extraction.text)

        inc(f"ingest.api.success.{parser_key}")

        return IngestResponse(
            filename=filename,
            size_bytes=len(data),
            classification=ClassificationPayload(
                category=cls.category, confidence=cls.confidence, counts=cls.counts
            ),
            parser_used=parser_key,
            parsed=parsed_model.dict(),
        )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def require_api_key(api_key: str = Depends(API_KEY_HEADER)):
    if api_key is None:
        raise HTTPException(status_code=401, detail="Missing API key")
    allowed = set(
        k.strip() for k in (os.getenv(API_KEY_ENV, "").split(",") if os.getenv(API_KEY_ENV) else [])
    )
    if api_key not in allowed:
        raise HTTPException(status_code=403, detail="Invalid API key")


@app.post("/ingest/upload", response_model=IngestResponse, dependencies=[Depends(require_api_key)])
async def ingest_upload(file: UploadFile = File(...)):
    if file.content_type and "pdf" not in file.content_type.lower():
        raise HTTPException(status_code=400, detail="Only PDF uploads are supported")

    data = await file.read()
    response = await _ingest_pdf_bytes(file.filename or "upload.pdf", data)
    return JSONResponse(status_code=200, content=response.dict())


@app.post("/ingest/from-url", response_model=IngestResponse, dependencies=[Depends(require_api_key)])
async def ingest_from_url(url: str):
    # Reuse downloader for timeout/retries + PDF validation
    result = await download_pdf(url, dest_dir=tempfile.gettempdir())
    if result.status != "ok" or not result.path:
        raise HTTPException(status_code=400, detail=f"Failed to download PDF: {result.error}")
    try:
        with open(result.path, "rb") as f:
            data = f.read()
        response = await _ingest_pdf_bytes(url, data)
        return JSONResponse(status_code=200, content=response.dict())
    finally:
        if result.path and os.path.exists(result.path):
            try:
                os.remove(result.path)
            except OSError:
                pass


def _latest_reports(category: str, limit: int = 1) -> List[LatestReport]:
    try:
        entries = discover_reports(category, limitstart=0)
        latest = entries[:limit]
        return [
            LatestReport(
                category=e.category,
                title=e.title,
                date=e.date,
                time_24h=e.time_24h,
                pdf_url=e.pdf_url,
                published_at=e.published_at,
            )
            for e in latest
        ]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch latest reports: {exc}")


@app.get("/reports/weather/latest", response_model=List[LatestReport], dependencies=[Depends(require_api_key)])
async def latest_weather(limit: int = 1):
    return _latest_reports("weather", limit=limit)


@app.get("/reports/landslide/latest", response_model=List[LatestReport], dependencies=[Depends(require_api_key)])
async def latest_landslide(limit: int = 1):
    return _latest_reports("landslide", limit=limit)


@app.get("/reports/water-level/latest", response_model=List[LatestReport], dependencies=[Depends(require_api_key)])
async def latest_water(limit: int = 1):
    return _latest_reports("water_level", limit=limit)


@app.get("/health")
async def health():
    return {"status": "ok"}
