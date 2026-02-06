# Utils Directory Structure

The `utils` directory contains utility functions and helpers used throughout the Artalytics API.

## Directory Structure

```
utils/
├── formatters/            # Data formatting utilities
│   └── data_formatters.py
├── helpers/               # Helper utilities
│   ├── date_utils.py
│   ├── file_utils.py
│   └── string_utils.py
├── validators/            # Data validation utilities
│   └── data_validators.py
└── converters/            # Data conversion utilities
```

## Module Responsibilities

### Formatters

The `formatters` directory contains utilities for formatting data:

- `data_formatters.py`: Functions for formatting currencies, percentages, and numbers

### Helpers

The `helpers` directory contains general helper utilities:

- `date_utils.py`: Date manipulation and formatting utilities
- `file_utils.py`: File I/O utilities
- `string_utils.py`: String manipulation utilities

### Validators

The `validators` directory contains data validation utilities:

- `data_validators.py`: Functions for validating emails, dates, phone numbers, and URLs

### Converters

The `converters` directory is reserved for data conversion utilities. 