"""Report text for pasting into IFS, and PASS/FAIL."""
import models

LABEL_WIDTH = 32

# Approval columns a test may be required to pass. Which ones actually count is
# set by "pass_requires" in config.json (default: all but environmental_approved).
APPROVAL_COLUMNS = [
    "communication_approved",
    "calibration_approved",
    "power_approved",
    "environmental_approved",
]


def ifs_report(row):
    """Every parameter of the test, in file order, one per line (blank values included).

    Each line is the padded label, a colon and the value: ``Battery voltage : 16.35``.
    Unnamed "Free" placeholder columns are not parameters and are left out.
    """
    return "\n".join(
        f"{name.ljust(LABEL_WIDTH)}: {value}".rstrip()
        for name, value in models.fields(row)
    )


def is_pass(row, required=APPROVAL_COLUMNS):
    """PASS when every column in ``required`` is 1. None if no rule is configured."""
    if not required:
        return None
    vals = [row[c] for c in required if row[c] is not None]
    return bool(vals) and all(v == 1 for v in vals)
