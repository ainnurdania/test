"""Configuration settings for the Artalytics API."""
import os
from pathlib import Path
from typing import Dict, Any
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

env_path = Path(__file__).resolve().parent.parent.parent / ".env" / ".env"
load_dotenv(dotenv_path=env_path)


class Settings(BaseSettings):
    """Application settings."""
    
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "Artalytics API"
    
    # Company name to database key mapping
    COMPANY_DB_MAPPING: Dict[str, str] = {
        "Corroserv": "corroserv",
        "Alleviate": "alleviate",
        "Baroque": "baroque",
     }
    
    # Client-specific database configurations
    DATABASE_CONFIGS: Dict[str, Dict[str, Any]] = {
        "corroserv": {
            "url":  os.environ.get("CORROSERV_DATABASE_URL"),
            "echo": False
        },
        "alleviate": {
            "url":  os.environ.get("ALLEVIATE_DATABASE_URL"),
            "echo": False
        },
        "baroque": {
            "url": os.environ.get("BAROQUE_DATABASE_URL"),
            "echo": False
        },
    }
    
    def get_db_config(self, company_name: str) -> Dict[str, Any]:
        """Get database configuration for a company.
        
        Args:
            company_name: Full company name
            
        Returns:
            Database configuration dictionary
            
        Raises:
            KeyError: If company has no database configuration
        """
        db_key = self.COMPANY_DB_MAPPING.get(company_name)
        if not db_key:
            raise KeyError(
                f"No database mapping found for company: {company_name}"
            )
        
        config = self.DATABASE_CONFIGS.get(db_key)
        if not config:
            raise KeyError(
                f"No database config found for key: {db_key}"
            )
            
        return config
    
    class Config:
        """Pydantic config."""
        
        case_sensitive = True
        env_file = ".env"


settings = Settings() 