"""Database manager module for handling multi-client database operations."""
from dataclasses import dataclass, field
from typing import Optional, Set
import logging
import polars as pl
from sqlalchemy.orm import Session
from sqlalchemy.engine import Engine
from sqlalchemy import inspect

from app.db.db_purchasing import DBPurchasing
from app.db.connection import db_connection_manager
from app.utils.logging import format_log

logger = logging.getLogger(__name__)


@dataclass
class DBTableManager(DBPurchasing):
    """Top-level database manager class for all database operations."""

    company_name: str = field(default="")
    site_name_str: str = field(default="")
    company_name_str: str = field(default="", init=False)

    _session: Optional[Session] = field(default=None, init=False, repr=False)
    _engine: Optional[Engine] = field(default=None, init=False, repr=False)
    _available_tables: Set[str] = field(default_factory=set, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.company_name:
            logger.warning(
                format_log(
                    "db_init_skip",
                    "No company name provided, skipping initialization",
                    company=self.company_name
                )
            )
            return

        self.company_name_str = self.company_name

        try:
            self._engine = db_connection_manager.get_engine(self.company_name)

            if not self._session:
                self._session = db_connection_manager.get_session(self.company_name)

            inspector = inspect(self._engine)
            schemas = inspector.get_schema_names()

            all_tables: list[str] = []
            for schema in schemas:
                tables = inspector.get_table_names(schema=schema)
                all_tables.extend(tables)

                logger.debug(
                    format_log(
                        "db_schema_tables",
                        f"Tables in schema '{schema}'",
                        company=self.company_name,
                        schema=schema,
                        tables=tables
                    )
                )

            self._available_tables = set(all_tables)

            logger.info(
                format_log(
                    "db_tables_loaded",
                    "Database tables enumerated",
                    company=self.company_name,
                    table_count=len(self._available_tables),
                    schemas=schemas
                )
            )

        except Exception as e:
            logger.error(
                format_log(
                    "db_init_error",
                    "Failed to initialize database manager",
                    company=self.company_name,
                    error=str(e)
                ),
                exc_info=True
            )
            self._engine = None
            self._session = None
            self._available_tables = set()
            raise

    def set_session(self, session: Session) -> None:
        self._session = session

    def _check_table_exists(self, table_name: str) -> bool:
        exists = table_name in self._available_tables
        if not exists:
            logger.warning(
                format_log(
                    "db_table_not_found",
                    "Requested table not found in database",
                    company=self.company_name,
                    table=table_name,
                    available_tables=sorted(self._available_tables)
                )
            )
        return exists

    def get_table(self, table_name: str) -> pl.DataFrame:
        """Get a database table as a Polars DataFrame."""
        if not self.company_name:
            raise ValueError("Company name required for database operations")

        if not self._engine:
            logger.error(
                format_log(
                    "db_connection_missing",
                    "No database connection available",
                    company=self.company_name
                )
            )
            return pl.DataFrame()

        if not self._check_table_exists(table_name):
            raise ValueError(
                f"Table '{table_name}' not found for company '{self.company_name}'"
            )

        try:
            logger.debug(
                format_log(
                    "db_table_fetch_start",
                    "Starting table fetch",
                    company=self.company_name,
                    table=table_name
                )
            )

            query = f"SELECT * FROM {table_name}"

            df = pl.read_database(
                query=query,
                connection=self._engine,
                infer_schema_length=10_000
            )

            logger.debug(
                format_log(
                    "db_table_fetch_success",
                    "Table data retrieved successfully",
                    company=self.company_name,
                    table=table_name,
                    row_count=df.height
                )
            )

            return df

        except Exception as e:
            logger.error(
                format_log(
                    "db_table_fetch_error",
                    "Failed to fetch table data",
                    company=self.company_name,
                    table=table_name,
                    error=str(e)
                ),
                exc_info=True
            )
            raise

    def close(self) -> None:
        if self._session is not None:
            logger.debug(
                format_log(
                    "db_manager_cleanup",
                    "Cleaning up database manager resources",
                    company=self.company_name
                )
            )

            self._session = None
            self._engine = None
            self._available_tables = set()

    def __del__(self) -> None:
        self.close()
