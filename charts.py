"""Voltage level of one reading against the configured limits (for the React voltage chart)."""


def level(value, limits):
    """"red", "amber" or None for ``value`` against {"red_at_or_below", "amber_below"}."""
    if value is None:
        return None
    if limits["red_at_or_below"] is not None and value <= limits["red_at_or_below"]:
        return "red"
    if limits["amber_below"] is not None and value < limits["amber_below"]:
        return "amber"
    return None
