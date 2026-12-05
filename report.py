"""Report text for pasting into IFS, and PASS/FAIL."""
import models

LABEL_WIDTH = 32

# Approval columns a test may be required to pass. Which ones actually count is
# set by "pass_requires" in config.json (default: all of them).
APPROVAL_COLUMNS = [
    "communication_approved",
    "calibration_approved",
    "power_approved",
    "environmental_approved",
]


def ifs_report(row):
    """Every non-empty parameter of the test, in file order, with no blank lines.

    Each parameter is the padded label and colon, then its value on the next line,
    as in the legacy report.
    """
    return "\n".join(
        f"{name.ljust(LABEL_WIDTH)}:\n{value}"
        for name, value in models.fields(row)
        if value != ""
    )


def is_pass(row, required=APPROVAL_COLUMNS):
    """PASS when every column in ``required`` is 1. None if no rule is configured."""
    if not required:
        return None
    vals = [row[c] for c in required if row[c] is not None]
    return bool(vals) and all(v == 1 for v in vals)
