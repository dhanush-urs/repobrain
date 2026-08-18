"""
Logging configuration for RepoBrain API.
"""
import logging
import sys

from app.core.logging_config import setup_structured_logging

def configure_logging() -> None:
    """Configure application logging."""
    setup_structured_logging()