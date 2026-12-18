"""The product features (attributes) all stores use, and how to compare them (D21)."""

# key -> how its value is written, with examples; the stores' catalogs follow this
ATTRIBUTES = {
    "color": "lowercase word, e.g. black, white, blue",
    "length": "number and m, e.g. 1m, 2m",
    "wattage": "number and W, e.g. 65W",
    "capacity": "number and unit, e.g. 1L, 1.7L, 10000mAh",
    "layout": "keyboard layout, e.g. US",
    "resolution": "e.g. 1080p",
    "ports": "a number, e.g. 4",
    "noise_cancelling": "yes",
    "type": "e.g. burr (coffee grinder)",
}


def normalize(value) -> str:
    """Compare features the way a person would: ignore case and spaces ("65w" = "65W", "1.7 L" = "1.7L")."""
    return "".join(str(value).split()).lower()
