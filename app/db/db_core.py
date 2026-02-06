"""
Core database functionality for connecting to and querying the database.
"""
from dataclasses import dataclass
from typing import Optional

import polars as pl

from app.db.connection import db_connection_manager


@dataclass
class DBCore:
    """Base class for database operations."""

    site_name_str: Optional[str] = None
    company_name_str: Optional[str] = None

    def __post_init__(self):
        """Initialize database settings."""
        # No initialization needed at this level
        pass

    def get_table(self, table_name: str) -> pl.DataFrame:
        """
        Get a table from the database (Polars).
        """
        if not self.company_name_str:
            print(f"WARNING: Cannot get table '{table_name}'.")
            print("No company name specified.")
            return pl.DataFrame()

        try:
            engine = db_connection_manager.get_engine(self.company_name_str)
            return pl.read_database(
                query=f"SELECT * FROM {table_name}",
                connection=engine
            )
        except Exception as e:
            print(f"ERROR: Failed to get table '{table_name}': {str(e)}")
            return pl.DataFrame()

    # Helper methods for categorization
    def _get_overdue_category_from_days_overdue(
        self, days_overdue: int
    ) -> str:
        """
        Get the overdue category based on days overdue.

        Args:
            days_overdue: Number of days overdue

        Returns:
            String representing the overdue category
        """
        days_overdue = int(days_overdue)
        if days_overdue == 0:
            return "-"
        elif 0 < days_overdue <= 10:
            return "1-10 days"
        elif 10 < days_overdue <= 30:
            return "11-30 days"
        elif 30 < days_overdue <= 60:
            return "31-60 days"
        elif 60 < days_overdue <= 90:
            return "61-90 days"
        elif days_overdue > 90:
            return "90+ days"
        else:
            return "N/A"

