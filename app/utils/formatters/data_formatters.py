"""Data formatting utility functions for the Artalytics API."""
import json
from decimal import Decimal


def format_currency(amount, currency_symbol='$', decimal_places=2):
    """Format amount as currency.
    
    Args:
        amount: Amount to format
        currency_symbol: Currency symbol
        decimal_places: Number of decimal places
        
    Returns:
        Formatted currency string
    """
    return f"{currency_symbol}{float(amount):.{decimal_places}f}"


def format_percentage(value, decimal_places=2):
    """Format value as percentage.
    
    Args:
        value: Value to format
        decimal_places: Number of decimal places
        
    Returns:
        Formatted percentage string
    """
    return f"{float(value) * 100:.{decimal_places}f}%"


def format_number(number, thousands_separator=',', decimal_separator='.',
                  decimal_places=2):
    """Format number with thousands separator.
    
    Args:
        number: Number to format
        thousands_separator: Thousands separator
        decimal_separator: Decimal separator
        decimal_places: Number of decimal places
        
    Returns:
        Formatted number string
    """
    integer_part = int(number)
    decimal_part = abs(number - integer_part)
    
    # Format integer part with thousands separator
    formatted_integer = '{:,}'.format(integer_part).replace(
        ',', thousands_separator
    )
    
    # Format decimal part
    if decimal_places > 0:
        # Remove "0." from the formatted decimal
        formatted_decimal = f"{decimal_part:.{decimal_places}f}"[2:]
        return f"{formatted_integer}{decimal_separator}{formatted_decimal}"
    
    return formatted_integer


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal objects."""
    
    def default(self, obj):
        """Convert Decimal to float for JSON serialization.
        
        Args:
            obj: Object to encode
            
        Returns:
            JSON serializable object
        """
        if isinstance(obj, Decimal):
            return float(obj)
        return super(DecimalEncoder, self).default(obj) 