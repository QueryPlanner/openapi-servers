from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware


from pydantic import BaseModel, Field
from datetime import datetime, timezone
from typing import Literal, Optional
import pytz
from dateutil import parser as dateutil_parser
import httpx
import os
from dotenv import load_dotenv

load_dotenv()

# -------------------------------
# Context7 Configuration
# -------------------------------

CONTEXT7_API_BASE_URL = "https://context7.com/api/v1"
CONTEXT7_API_KEY = os.environ.get("CONTEXT7_API_KEY", "")

app = FastAPI(
    title="Time Utilities & Context7 Documentation API",
    version="1.1.0",
    description="Provides secure UTC/local time retrieval, formatting, timezone conversion, comparison, and Context7 documentation fetching.",
)


origins = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -------------------------------
# Pydantic models
# -------------------------------


class FormatTimeInput(BaseModel):
    format: str = Field(
        "%Y-%m-%d %H:%M:%S", description="Python strftime format string"
    )
    timezone: str = Field(
        "UTC", description="IANA timezone name (e.g., UTC, America/New_York)"
    )


class ConvertTimeInput(BaseModel):
    timestamp: str = Field(
        ..., description="ISO 8601 formatted time string (e.g., 2024-01-01T12:00:00Z)"
    )
    from_tz: str = Field(
        ..., description="Original IANA time zone of input (e.g. UTC or Europe/Berlin)"
    )
    to_tz: str = Field(..., description="Target IANA time zone to convert to")


class ElapsedTimeInput(BaseModel):
    start: str = Field(..., description="Start timestamp in ISO 8601 format")
    end: str = Field(..., description="End timestamp in ISO 8601 format")
    units: Literal["seconds", "minutes", "hours", "days"] = Field(
        "seconds", description="Unit for elapsed time"
    )


class ParseTimestampInput(BaseModel):
    timestamp: str = Field(
        ..., description="Flexible input timestamp string (e.g., 2024-06-01 12:00 PM)"
    )
    timezone: str = Field(
        "UTC", description="Assumed timezone if none is specified in input"
    )


# -------------------------------
# Context7 Pydantic models
# -------------------------------


class ResolveLibraryInput(BaseModel):
    library_name: str = Field(
        ..., description="Name of the library to search for (e.g., 'react', 'fastapi', 'next.js')"
    )


class GetLibraryDocsInput(BaseModel):
    library_id: str = Field(
        ..., description="Context7-compatible library ID (e.g., '/vercel/next.js', '/tiangolo/fastapi')"
    )
    topic: Optional[str] = Field(
        None, description="Optional topic to focus documentation on (e.g., 'hooks', 'routing', 'authentication')"
    )
    tokens: Optional[int] = Field(
        5000, description="Maximum number of tokens to fetch (default: 5000)"
    )


# -------------------------------
# Routes
# -------------------------------


@app.get("/get_current_utc_time", summary="Current UTC time")
def get_current_utc():
    """
    Returns the current time in UTC in ISO format.
    """
    return {"utc": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat()}


@app.get("/get_current_local_time", summary="Current Local Time")
def get_current_local():
    """
    Returns the current time in local timezone in ISO format.
    """
    return {"local_time": datetime.now().isoformat()}


@app.post("/format_time", summary="Format current time")
def format_current_time(data: FormatTimeInput):
    """
    Return the current time formatted for a specific timezone and format.
    """
    try:
        tz = pytz.timezone(data.timezone)
    except Exception:
        raise HTTPException(
            status_code=400, detail=f"Invalid timezone: {data.timezone}"
        )
    now = datetime.now(tz)
    try:
        return {"formatted_time": now.strftime(data.format)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid format string: {e}")


@app.post("/convert_time", summary="Convert between timezones")
def convert_time(data: ConvertTimeInput):
    """
    Convert a timestamp from one timezone to another.
    """
    try:
        from_zone = pytz.timezone(data.from_tz)
        to_zone = pytz.timezone(data.to_tz)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid timezone: {e}")

    try:
        dt = dateutil_parser.parse(data.timestamp)
        if dt.tzinfo is None:
            dt = from_zone.localize(dt)
        else:
            dt = dt.astimezone(from_zone)
        converted = dt.astimezone(to_zone)
        return {"converted_time": converted.isoformat()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid timestamp: {e}")


@app.post("/elapsed_time", summary="Time elapsed between timestamps")
def elapsed_time(data: ElapsedTimeInput):
    """
    Calculate the difference between two timestamps in chosen units.
    """
    try:
        start_dt = dateutil_parser.parse(data.start)
        end_dt = dateutil_parser.parse(data.end)
        delta = end_dt - start_dt
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid timestamps: {e}")

    seconds = delta.total_seconds()
    result = {
        "seconds": seconds,
        "minutes": seconds / 60,
        "hours": seconds / 3600,
        "days": seconds / 86400,
    }

    return {"elapsed": result[data.units], "unit": data.units}


@app.post("/parse_timestamp", summary="Parse and normalize timestamps")
def parse_timestamp(data: ParseTimestampInput):
    """
    Parse human-friendly input timestamp and return standardized UTC ISO time.
    """
    try:
        tz = pytz.timezone(data.timezone)
        dt = dateutil_parser.parse(data.timestamp)
        if dt.tzinfo is None:
            dt = tz.localize(dt)
        dt_utc = dt.astimezone(pytz.utc)
        return {"utc": dt_utc.isoformat()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not parse: {e}")


@app.get("/list_time_zones", summary="All valid time zones")
def list_time_zones():
    """
    Return a list of all valid IANA time zones.
    """
    return pytz.all_timezones


# -------------------------------
# Context7 Routes
# -------------------------------


def _get_context7_headers() -> dict:
    """Build headers for Context7 API requests."""
    headers = {"Content-Type": "application/json"}
    if CONTEXT7_API_KEY:
        headers["Authorization"] = f"Bearer {CONTEXT7_API_KEY}"
    return headers


@app.post("/context7/resolve_library", summary="Resolve library name to Context7 ID")
async def resolve_library(data: ResolveLibraryInput):
    """
    Resolves a package/product name to a Context7-compatible library ID and returns a list of matching libraries. You MUST call this function before 'get-library-docs' to obtain a valid Context7-compatible library ID UNLESS the user explicitly provides a library ID in the format '/org/project' or '/org/project/version' in their query. Selection Process: 1. Analyze the query to understand what library/package the user is looking for 2. Return the most relevant match based on: - Name similarity to the query (exact matches prioritized) - Description relevance to the query's intent - Documentation coverage (prioritize libraries with higher Code Snippet counts) - Source reputation (consider libraries with High or Medium reputation more authoritative) - Benchmark Score: Quality indicator (100 is the highest score) Response Format: - Return the selected library ID in a clearly marked section - Provide a brief explanation for why this library was chosen - If multiple good matches exist, acknowledge this but proceed with the most relevant one - If no good matches exist, clearly state this and suggest query refinements For ambiguous queries, request clarification before proceeding with a best-guess match.
    """
    api_key_missing = not CONTEXT7_API_KEY
    if api_key_missing:
        raise HTTPException(
            status_code=500,
            detail="CONTEXT7_API_KEY environment variable is not set"
        )
    
    url = f"{CONTEXT7_API_BASE_URL}/search"
    params = {"query": data.library_name}
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                url, 
                params=params, 
                headers=_get_context7_headers()
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504, 
            detail="Request to Context7 API timed out"
        )
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"Context7 API error: {e.response.text}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to resolve library: {str(e)}"
        )


@app.post("/context7/get_docs", summary="Fetch library documentation")
async def get_library_docs(data: GetLibraryDocsInput):
    """
    Fetches up-to-date documentation for a library. You must call 'resolve-library-id' first to obtain the exact Context7-compatible library ID required to use this tool, UNLESS the user explicitly provides a library ID in the format '/org/project' or '/org/project/version' in their query. Use mode='code' (default) for API references and code examples, or mode='info' for conceptual guides, narrative information, and architectural questions.
    """
    api_key_missing = not CONTEXT7_API_KEY
    if api_key_missing:
        raise HTTPException(
            status_code=500,
            detail="CONTEXT7_API_KEY environment variable is not set"
        )
    
    # Remove leading slash if present for URL construction
    library_path = data.library_id.lstrip("/")
    url = f"{CONTEXT7_API_BASE_URL}/{library_path}"
    
    params = {}
    if data.topic:
        params["topic"] = data.topic
    if data.tokens:
        params["tokens"] = data.tokens
    
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(
                url, 
                params=params, 
                headers=_get_context7_headers()
            )
            response.raise_for_status()
            
            # Try to parse as JSON first, fall back to plain text
            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                return response.json()
            else:
                # API returned plain text/markdown documentation
                return {
                    "content": response.text,
                    "library_id": data.library_id,
                    "topic": data.topic,
                    "format": "text"
                }
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504, 
            detail="Request to Context7 API timed out"
        )
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=e.response.status_code,
            detail=f"Context7 API error: {e.response.text}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to fetch documentation: {str(e)}"
        )
