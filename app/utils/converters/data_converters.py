"""Data conversion utility functions for the Artalytics API."""
import json
from datetime import datetime


def dict_to_json(data_dict):
    """Convert dictionary to JSON string.
    
    Args:
        data_dict: Dictionary to convert
        
    Returns:
        JSON string
    """
    return json.dumps(data_dict, indent=2)


def json_to_dict(json_str):
    """Convert JSON string to dictionary.
    
    Args:
        json_str: JSON string to convert
        
    Returns:
        Dictionary
    """
    return json.loads(json_str)


def datetime_to_unix_timestamp(dt):
    """Convert datetime to Unix timestamp.
    
    Args:
        dt: Datetime object
        
    Returns:
        Unix timestamp (seconds since epoch)
    """
    return int(dt.timestamp())


def unix_timestamp_to_datetime(timestamp):
    """Convert Unix timestamp to datetime.
    
    Args:
        timestamp: Unix timestamp (seconds since epoch)
        
    Returns:
        Datetime object
    """
    return datetime.fromtimestamp(timestamp)


def flatten_dict(d, parent_key='', sep='_'):
    """Flatten nested dictionary.
    
    Args:
        d: Dictionary to flatten
        parent_key: Parent key for nested dictionaries
        sep: Separator for keys
        
    Returns:
        Flattened dictionary
    """
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items) 