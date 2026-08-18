from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import logging
import uuid
from datetime import datetime

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        
        # Log detailed error internally
        logger.error(
            f"Unhandled exception - Request ID: {request_id}, "
            f"Path: {request.url.path}, "
            f"Error: {exc.__class__.__name__}: {str(exc)}",
            exc_info=True
        )
        
        # Return safe, structured error response
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error",
                "request_id": request_id,
                "timestamp": datetime.utcnow().isoformat(),
                "path": str(request.url.path),
                "recovery": "Please retry the request. If the problem persists, contact support with the request ID.",
            },
        )
    
    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        
        logger.warning(
            f"Validation error - Request ID: {request_id}, "
            f"Path: {request.url.path}, "
            f"Error: {str(exc)}"
        )
        
        return JSONResponse(
            status_code=400,
            content={
                "error": "Invalid request",
                "request_id": request_id,
                "timestamp": datetime.utcnow().isoformat(),
                "path": str(request.url.path),
                "detail": str(exc),
                "recovery": "Check your request parameters and try again.",
            },
        )