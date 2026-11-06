"""SpecFlow requirement extraction (Ali Aljasim): PDF / DOCX / TXT -> requirement records for detection."""
SCHEMA_VERSION = "1.1.0"      # requirement record shape; see schemas/requirement.schema.json
EXTRACTOR_VERSION = "extract_v1"

from .extract import ExtractionResult, extract_bytes, extract_document, extract_file, split_version  # noqa: E402
from .readers import SUPPORTED, ExtractionError  # noqa: E402

__all__ = ["ExtractionError", "ExtractionResult", "SUPPORTED", "extract_bytes", "extract_document", "extract_file",
           "split_version", "SCHEMA_VERSION", "EXTRACTOR_VERSION"]
