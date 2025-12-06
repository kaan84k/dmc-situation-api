"""
High-reliability PDF downloader with async HTTP, retries, timeout, and SHA256.

Requirements:
- aiohttp (install via: pip install aiohttp)
"""

import asyncio
import hashlib
import os
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

try:
    import aiohttp
except ImportError as exc:  # pragma: no cover - dependency hint
    raise SystemExit("Missing dependency: aiohttp. Install with `pip install aiohttp`") from exc


@dataclass
class DownloadResult:
    url: str
    status: str  # ok | failed
    path: Optional[str]
    checksum: Optional[str]
    error: Optional[str] = None


def _filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    name = os.path.basename(parsed.path)
    return name or "download.pdf"


async def download_pdf(
    url: str,
    dest_dir: str = "downloads",
    timeout_seconds: int = 30,
    retries: int = 3,
) -> DownloadResult:
    os.makedirs(dest_dir, exist_ok=True)
    filename = _filename_from_url(url)
    dest_path = os.path.join(dest_dir, filename)

    backoff = 1
    last_error = None

    async with aiohttp.ClientSession() as session:
        for attempt in range(1, retries + 1):
            try:
                resp_timeout = aiohttp.ClientTimeout(total=timeout_seconds)
                async with session.get(
                    url,
                    timeout=resp_timeout,
                    headers={"User-Agent": "DMC-PDF-Downloader/1.0"},
                ) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status}")

                    content_type = (resp.headers.get("Content-Type") or "").lower()

                    hasher = hashlib.sha256()
                    # Read first chunk eagerly to validate PDF signature
                    first_chunk = await resp.content.read(8192)
                    if not first_chunk:
                        raise ValueError("Empty response body")
                    if b"%PDF" not in first_chunk[:1024] and "pdf" not in content_type:
                        raise ValueError(f"Not a PDF (Content-Type: {content_type})")

                    with open(dest_path, "wb") as f:
                        f.write(first_chunk)
                        hasher.update(first_chunk)
                        async for chunk in resp.content.iter_chunked(65536):
                            f.write(chunk)
                            hasher.update(chunk)

                    checksum = hasher.hexdigest()
                    return DownloadResult(
                        url=url,
                        status="ok",
                        path=dest_path,
                        checksum=checksum,
                        error=None,
                    )
            except Exception as exc:
                last_error = str(exc)
                if attempt >= retries:
                    break
                await asyncio.sleep(backoff)
                backoff *= 2

    return DownloadResult(
        url=url,
        status="failed",
        path=None,
        checksum=None,
        error=last_error,
    )
