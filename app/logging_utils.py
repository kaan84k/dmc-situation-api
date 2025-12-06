"""
Logging setup using loguru with JSON-ready structured output.
"""
from loguru import logger
import sys


def setup_logging():
    logger.remove()
    logger.add(
        sys.stdout,
        level="INFO",
        format="{time:YYYY-MM-DDTHH:mm:ss.SSSZ} | {level} | {message}",
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
    return logger
