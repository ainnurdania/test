"""Logging utilities for the application."""
import json
import logging
from sqlalchemy import URL


def setup_logging() -> None:
    """Configure application-wide logging settings."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s'
    )
    
    # Set specific loggers to appropriate levels
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('fastapi').setLevel(logging.WARNING)


def format_log(event: str, message: str, **kwargs) -> str:
    """Format log message as JSON string.
    
    Args:
        event: Event identifier
        message: Log message
        **kwargs: Additional log data
        
    Returns:
        JSON formatted string
    """
    # Only include essential fields
    essential_fields = {
        'event': event,
        'msg': message
    }
    
    # Add only important context fields
    important_fields = ['company', 'table', 'row_count', 'error', 'db_url']
    for field in important_fields:
        if field in kwargs:
            essential_fields[field] = kwargs[field]
            
    return json.dumps(essential_fields)


def mask_connection_url(url: URL) -> str:
    """Mask sensitive information in connection URL.
    
    Masks password in database URL for secure logging.
    
    Args:
        url: SQLAlchemy URL object
        
    Returns:
        str: Masked URL string
    """
    if not url:
        return ""
    url_str = str(url)
    if url.password:
        url_str = url_str.replace(url.password, "***")
    return url_str


# Create module-level logger
logger = logging.getLogger(__name__) 