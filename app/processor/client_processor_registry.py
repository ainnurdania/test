from typing import List, Optional, Type, Any
from app.processor.base import ClientProcessor
from app.processor.corroserv_processor import CorroservProcessor
# from app.processor.alleviate_processor import AlleviateProcessor
# from app.processor.baroque_processor import BaroqueProcessor


class ClientProcessorRegistry:
    def __init__(self):
        self.processor_classes: List[Type[ClientProcessor]] = [
            CorroservProcessor,
            # AlleviateProcessor,
            # BaroqueProcessor,
        ]

    def get_processor(self, db_table_manager) -> Optional[ClientProcessor]:
        for processor_class in self.processor_classes:
            processor = processor_class(db_table_manager=db_table_manager)
            if processor.is_applicable():
                return processor
        return None

    def call_processor_method(
        self, method_name: str, db_table_manager, *args, **kwargs
    ) -> Any:
        """
        Call a method on the appropriate processor if it exists.
        
        This is a generic method that can be used to call any method on a
        processor, including client-specific methods that aren't part of the
        base interface.
        
        Args:
            method_name: The name of the method to call
            db_table_manager: The database table manager to use
            *args: Positional arguments to pass to the method
            **kwargs: Keyword arguments to pass to the method
            
        Returns:
            The result of the method call, or None if the method doesn't exist
            or no processor is applicable
        """
        processor = self.get_processor(db_table_manager)
        if processor and hasattr(processor, method_name):
            method = getattr(processor, method_name)
            if callable(method):
                return method(*args, **kwargs)
        return None


processor_registry = ClientProcessorRegistry()
