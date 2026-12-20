
import re
from datetime import date, datetime

from rapidocr import RapidOCR


class ExpiryDateDetector:
    """Extract and identify possible expiry dates from product images."""

    DATE_PATTERNS = [
        (r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b", "%Y-%m-%d"),
        (r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{4}\b", None),
        (r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2}\b", None),
    ]

    EXPIRY_KEYWORDS = (
        "EXP",
        "EXPIRY",
        "EXPIRES",
        "BEST BEFORE",
        "BEST BEFORE END",
        "USE BY",
        "BBE",
    )

    NON_EXPIRY_KEYWORDS = (
        "MFG",
        "MANUFACTURED",
        "PRODUCTION",
        "PKD",
        "PACKED",
    )

    def __init__(self):
        self.ocr = RapidOCR()

    def extract_text(self, image_path):
        """Extract text and OCR confidence from an image."""

        result = self.ocr(image_path)

        if not result:
            return []

        extracted = []

        for item in result:
            if not item:
                continue

            text = str(item[1]).strip()
            confidence = float(item[2])

            if text:
                extracted.append({
                    "text": text,
                    "confidence": round(confidence, 4),
                })

        return extracted

    @staticmethod
    def _parse_date(value):
        """Convert recognized date strings to ISO format."""

        value = value.strip()

        for fmt in (
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%d.%m.%Y",
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%m.%d.%Y",
        ):
            try:
                parsed = datetime.strptime(value, fmt).date()

                # Reject implausible years.
                if not 2000 <= parsed.year <= 2100:
                    continue

                return parsed.isoformat()

            except ValueError:
                continue

        return None

    def detect(self, image_path):
        """
        Extract possible expiry dates.

        Returns candidates for user confirmation.
        Does not automatically save anything.
        """

        extracted = self.extract_text(image_path)

        full_text = " ".join(
            item["text"] for item in extracted
        )

        normalized_text = full_text.upper()

        has_expiry_keyword = any(
            keyword in normalized_text
            for keyword in self.EXPIRY_KEYWORDS
        )

        has_non_expiry_keyword = any(
            keyword in normalized_text
            for keyword in self.NON_EXPIRY_KEYWORDS
        )

        candidates = []

        for pattern, _ in self.DATE_PATTERNS:
            for match in re.finditer(pattern, full_text):
                raw_date = match.group()

                parsed_date = self._parse_date(raw_date)

                if parsed_date is None:
                    continue

                candidates.append({
                    "raw_date": raw_date,
                    "expiry_date": parsed_date,
                    "confidence": (
                        "higher"
                        if has_expiry_keyword
                        else "needs_confirmation"
                    ),
                    "has_expiry_keyword": has_expiry_keyword,
                    "has_non_expiry_keyword": has_non_expiry_keyword,
                })

        # Remove duplicate dates.
        unique = {}

        for candidate in candidates:
            unique[candidate["expiry_date"]] = candidate

        return {
            "extracted_text": extracted,
            "full_text": full_text,
            "candidates": list(unique.values()),
            "requires_confirmation": True,
        }
