"""
Custom exceptions — generic HTTPException(500) har jagah dalne se better
hai specific exception classes banake ek jagah se handle karna.
"""

import logging
import os
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError


class PrepMateException(Exception):
    """Base class — sab custom exceptions isi se extend karenge."""
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


class DocumentProcessingError(PrepMateException):
    def __init__(self, message: str = "Failed to process document"):
        super().__init__(message, status_code=500)


class NoStudyMaterialError(PrepMateException):
    def __init__(self, topic: str):
        super().__init__(f"No study material found for topic '{topic}'", status_code=404)


class QuizGenerationError(PrepMateException):
    def __init__(self, message: str = "Could not generate valid quiz questions"):
        super().__init__(message, status_code=422)


class ModelConfigurationError(PrepMateException):
    def __init__(self, message: str = "The language model service is not configured"):
        super().__init__(message, status_code=503)


class RevisionGenerationError(PrepMateException):
    def __init__(self, message: str = "Could not generate grounded revision notes"):
        super().__init__(message, status_code=502)


AI_ERROR_MESSAGES = {
    "configuration": "The AI service is not configured correctly. Check GROQ_API_KEY on the server.",
    "rate_limit": "The AI service is busy. Please retry in a minute.",
    "model": "The configured AI model is unavailable.",
    "connection": "Could not reach the AI service.",
}


class AIServiceError(PrepMateException):
    def __init__(self, message: str):
        super().__init__(message, status_code=502)


def translate_ai_error(exc: Exception, *, context: str = "AI request") -> AIServiceError:
    """Translate provider failures without returning provider text to a client."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    diagnostic = str(exc).lower()
    if status in (401, 403) or any(
        value in diagnostic
        for value in ("invalid api key", "api key is invalid", "incorrect api key", "unauthorized", "authentication")
    ) or (
        "groq_api_key" in diagnostic
        and any(value in diagnostic for value in ("not configured", "missing"))
    ):
        category = "configuration"
    elif status == 429 or "ratelimit" in name or "rate limit" in diagnostic:
        category = "rate_limit"
    elif status == 404 or (
        "model" in diagnostic
        and any(value in diagnostic for value in ("not found", "deprecated", "does not exist", "unavailable", "unsupported"))
    ):
        category = "model"
    elif "timeout" in name or "timeout" in diagnostic or "connection" in name or "network" in diagnostic:
        category = "connection"
    else:
        category = "connection"

    # Keep useful server diagnostics while removing credentials and never add
    # the provider response to an API response or persisted document state.
    raw = str(exc)
    key = os.getenv("GROQ_API_KEY", "")
    if key:
        raw = raw.replace(key, "[REDACTED]")
    raw = re.sub(r"gsk_[A-Za-z0-9_-]+", "[REDACTED]", raw)
    logging.getLogger(__name__).error("%s failed (%s): %s", context, category, raw[:1000])
    return AIServiceError(AI_ERROR_MESSAGES[category])


def register_exception_handlers(app: FastAPI):
    @app.exception_handler(PrepMateException)
    async def prepmate_exception_handler(request: Request, exc: PrepMateException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    @app.exception_handler(OperationalError)
    async def database_operation_handler(request: Request, exc: OperationalError):
        original = getattr(exc, "orig", exc)
        code = getattr(original, "pgcode", None) or getattr(original, "sqlstate", None)
        diagnostic = str(original).lower()
        if code == "28P01" or "password authentication failed" in diagnostic:
            detail = "Database login failed. Check the PostgreSQL credentials in DATABASE_URL."
        elif code == "3D000" or ("database" in diagnostic and "does not exist" in diagnostic):
            detail = "The configured PostgreSQL database does not exist. Check DATABASE_URL and create the database."
        elif any(fragment in diagnostic for fragment in ("connection refused", "could not connect", "server is not running", "no connection could be made")):
            detail = "PostgreSQL is unavailable. Start the server and check its host and port."
        else:
            detail = "The database operation failed. Check PostgreSQL connectivity and the API logs."
        return JSONResponse(status_code=503, content={"detail": detail})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        # Yeh sirf truly unexpected errors ke liye hai — koi bhi
        # HTTPException ya PrepMateException isse pehle hi handle ho chuki hogi
        return JSONResponse(
            status_code=500,
            content={"detail": "Something went wrong. Please try again."},
        )
