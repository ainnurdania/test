"""String utility functions for the Artalytics API."""


def snake_to_camel(snake_str):
    """Convert snake_case string to camelCase.

    Args:
        snake_str: String in snake_case format

    Returns:
        String in camelCase format
    """
    components = snake_str.split("_")
    return components[0] + "".join(x.title() for x in components[1:])


def camel_to_snake(camel_str):
    """Convert camelCase string to snake_case.

    Args:
        camel_str: String in camelCase format

    Returns:
        String in snake_case format
    """
    import re

    snake_str = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", camel_str)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", snake_str).lower()


def truncate(text, max_length=100, suffix="..."):
    """Truncate text to a maximum length.

    Args:
        text: Text to truncate
        max_length: Maximum length of the truncated text
        suffix: Suffix to add to truncated text

    Returns:
        Truncated text
    """
    if len(text) <= max_length:
        return text
    return text[: max_length - len(suffix)] + suffix


def get_excel_column_letter(col_idx):
    col_letter = ""
    while col_idx >= 0:
        col_letter = chr(col_idx % 26 + 65) + col_letter
        col_idx = col_idx // 26 - 1
    return col_letter
