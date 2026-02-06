from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class ClientProcessor(ABC):
    db_table_manager: Any

    @abstractmethod
    def is_applicable(self) -> bool:
        """Return True if this processor applies to the given client."""
        pass
