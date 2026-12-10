"""Level of one reading against the configured limits (for the React voltage and current charts)."""


def level(value, limits):
    """"red", "amber" or None for ``value`` against {"red_at_or_below", "amber_below"}."""
    if value is None:
        return None
    if limits["red_at_or_below"] is not None and value <= limits["red_at_or_below"]:
        return "red"
    if limits["amber_below"] is not None and value < limits["amber_below"]:
        return "amber"
    return None


def level_above(value, limits):
    """Current draw: "red"/"amber" when its size is above {"red_above", "amber_above"}."""
    if value is None:
        return None
    if limits["red_above"] is not None and value > limits["red_above"]:
        return "red"
    if limits["amber_above"] is not None and value > limits["amber_above"]:
        return "amber"
    return None


def level_below(value, limits):
    """Charge current: "red"/"amber" when below {"red_below", "amber_below"}."""
    if value is None:
        return None
    if limits["red_below"] is not None and value < limits["red_below"]:
        return "red"
    if limits["amber_below"] is not None and value < limits["amber_below"]:
        return "amber"
    return None
