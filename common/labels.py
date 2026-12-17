"""Short human-readable labels, shared by the CLI and the web UI."""


def offer_label(offer):
    """Product name with its attributes, e.g. 'Wireless Mouse M185 (color: white)'."""
    details = ", ".join(f"{key}: {value}" for key, value in offer.attributes.items())
    return f"{offer.name} ({details})" if details else offer.name
