from typing import List, Optional, Type
from app.processor.base import ClientProcessor
from app.processor.corroserv_processor import CorroservProcessor
from app.processor.alleviate_processor import AlleviateProcessor
from app.processor.baroque_processor import BaroqueProcessor


class ClientProcessorRegistry:
    def __init__(self):
        self.processor_classes: List[Type[ClientProcessor]] = [
            CorroservProcessor,
            AlleviateProcessor,
            BaroqueProcessor,
        ]

    def get_processor(self, db_table_manager) -> Optional[ClientProcessor]:
        for processor_class in self.processor_classes:
            processor = processor_class(db_table_manager=db_table_manager)
            if processor.is_applicable():
                return processor
        return None


processor_registry = ClientProcessorRegistry()
