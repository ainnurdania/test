"""Date utility functions for the Artalytics API."""
from datetime import datetime, timedelta
import pytz


def get_current_utc_time():
    """Get current UTC time.
    
    Returns:
        Current UTC time as datetime object
    """
    return datetime.now(pytz.UTC)


def format_date(date_obj, format_str="%Y-%m-%d"):
    """Format date object to string.
    
    Args:
        date_obj: Date object to format
        format_str: Format string
        
    Returns:
        Formatted date string
    """
    return date_obj.strftime(format_str)


def parse_date(date_str, format_str="%Y-%m-%d"):
    """Parse date string to date object.
    
    Args:
        date_str: Date string to parse
        format_str: Format string
        
    Returns:
        Parsed date object
    """
    return datetime.strptime(date_str, format_str)


def get_date_range(start_date, end_date):
    """Get list of dates between start_date and end_date.
    
    Args:
        start_date: Start date
        end_date: End date
        
    Returns:
        List of dates between start_date and end_date
    """
    delta = end_date - start_date
    return [start_date + timedelta(days=i) for i in range(delta.days + 1)] 