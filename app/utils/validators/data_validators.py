"""Data validation utility functions for the Artalytics API."""
import re
from datetime import datetime


def is_valid_email(email):
    """Check if email is valid.
    
    Args:
        email: Email to check
        
    Returns:
        True if email is valid, False otherwise
    """
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))


def is_valid_date(date_str, format_str="%Y-%m-%d"):
    """Check if date string is valid.
    
    Args:
        date_str: Date string to check
        format_str: Format string
        
    Returns:
        True if date string is valid, False otherwise
    """
    try:
        datetime.strptime(date_str, format_str)
        return True
    except ValueError:
        return False


def is_valid_phone_number(phone_number):
    """Check if phone number is valid.
    
    Args:
        phone_number: Phone number to check
        
    Returns:
        True if phone number is valid, False otherwise
    """
    pattern = r'^\+?[0-9]{10,15}$'
    return bool(re.match(pattern, phone_number))


def is_valid_url(url):
    """Check if URL is valid.
    
    Args:
        url: URL to check
        
    Returns:
        True if URL is valid, False otherwise
    """
    pattern = r'^(http|https)://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$'
    return bool(re.match(pattern, url)) 