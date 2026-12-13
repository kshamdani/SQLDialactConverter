"""Convert a handful of T-SQL constructs to SQLite or PostgreSQL syntax."""
from .converter import ConversionResult, convert, convert_sql, SUPPORTED_DIALECTS

__all__ = ["ConversionResult", "convert", "convert_sql", "SUPPORTED_DIALECTS"]
__version__ = "0.1.0"
