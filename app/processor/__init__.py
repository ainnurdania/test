"""
Processors package initialization.

This package contains data processors for the Artalytics API.
"""
# from app.processor.client_processor import ClientProcessor
from app.processor.client_processor_registry import ClientProcessorRegistry

__all__ = [
    "CorroservProcessor",
    "AlleviateProcessor",
    "ClientProcessor",
    "ClientProcessorRegistry",
]