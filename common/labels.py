"""Short human-readable labels, shared by the CLI and the web UI."""

MARKDOWN_SPECIAL = "\\`*_[]()<>|#$~!"    # characters that could make store text into markup (links, tables, HTML)


def offer_label(offer):
    """Product name with its attributes, e.g. 'Wireless Mouse M185 (color: white)'."""
    details = ", ".join(f"{key}: {value}" for key, value in offer.attributes.items())
    return f"{offer.name} ({details})" if details else offer.name


def markdown_safe(text) -> str:
    """Text from a store or an error, shown as plain text in markdown: every markup character is escaped
    and line breaks become spaces, so it can't become a link, a table row, a heading or HTML (M6)."""
    text = " ".join(str(text).split())
    return "".join(f"\\{ch}" if ch in MARKDOWN_SPECIAL else ch for ch in text)
