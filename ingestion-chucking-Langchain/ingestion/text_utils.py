import logging

logger = logging.getLogger(__name__)


def sanitize_unicode_text(text: str) -> str:
    if text is None:
        return ""

    text = str(text)

    invalid_count = sum(
        1 for char in text
        if 0xD800 <= ord(char) <= 0xDFFF
    )

    if invalid_count:
        logger.warning(
            "Replacing %d invalid Unicode characters",
            invalid_count
        )

    # Replace isolated surrogate characters with U+FFFD.
    return "".join(
        "\uFFFD" if 0xD800 <= ord(char) <= 0xDFFF else char
        for char in text
    )


def sanitize_metadata(metadata: dict) -> dict:
    clean = {}

    for key, value in metadata.items():

        clean_key = sanitize_unicode_text(key)

        if isinstance(value, str):
            clean[clean_key] = sanitize_unicode_text(value)

        elif isinstance(value, list):
            clean[clean_key] = [
                sanitize_unicode_text(v) if isinstance(v, str) else v
                for v in value
            ]

        elif isinstance(value, dict):
            clean[clean_key] = sanitize_metadata(value)

        else:
            clean[clean_key] = value

    return clean