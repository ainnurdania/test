"""Database connection manager for multiple client databases."""
from typing import Dict
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, scoped_session
from sqlalchemy.pool import QueuePool

from app.core.config import settings
from app.utils.logging import logger, format_log, mask_connection_url

# Base class for SQLAlchemy models
Base = declarative_base()


class DBConnectionManager:
    """
    Database connection manager for multiple client databases.
    
    This class manages connections to different client databases based on the
    company name provided. It uses connection pooling for better performance
    and resource management.
    """
    
    def __init__(self):
        """Initialize the connection manager."""
        self._engines: Dict[str, Engine] = {}
        self._session_factories: Dict[str, scoped_session] = {}
        
    def get_engine(self, company_name: str) -> Engine:
        """
        Get the database engine for a specific company.
        
        Args:
            company_name: The name of the company/client
            
        Returns:
            SQLAlchemy engine for the specified company
            
        Raises:
            KeyError: If no database configuration exists for the company
        """
        # Get database config for this company
        db_config = settings.get_db_config(company_name)
            
        # If engine doesn't exist, create it with connection pooling
        if company_name not in self._engines:
            logger.debug(
                format_log(
                    "db_engine_create",
                    "Creating database engine with connection pool",
                    company=company_name
                )
            )
            
            # Create engine with connection pooling
            self._engines[company_name] = create_engine(
                db_config["url"],
                echo=db_config.get("echo", False),
                poolclass=QueuePool,
                pool_size=5,  # Number of connections to maintain
                max_overflow=10,  # Max extra connections when pool is full
                pool_timeout=30,  # Seconds to wait for available connection
                pool_recycle=1800  # Recycle connections after 30 minutes
            )
            
            # Create scoped session factory
            self._session_factories[company_name] = scoped_session(
                sessionmaker(
                    autocommit=False,
                    autoflush=False,
                    bind=self._engines[company_name]
                )
            )
            
            # Log new connection pool creation
            logger.info(
                format_log(
                    "db_connect_success",
                    "Database connection established",
                    company=company_name,
                    db_url=mask_connection_url(self._engines[company_name].url)
                )
            )
            
        return self._engines[company_name]
    
    def get_session(self, company_name: str) -> Session:
        """
        Get a database session for a specific company.
        
        Args:
            company_name: The name of the company/client
            
        Returns:
            SQLAlchemy session for the specified company
        """
        # Ensure engine exists
        self.get_engine(company_name)
        
        # Return scoped session
        return self._session_factories[company_name]()
    
    def remove_session(self, company_name: str) -> None:
        """
        Remove the current session from the registry.
        
        Args:
            company_name: The name of the company/client
        """
        if company_name in self._session_factories:
            self._session_factories[company_name].remove()


# Create a singleton instance
db_connection_manager = DBConnectionManager() 