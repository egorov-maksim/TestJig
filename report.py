"""Legacy report text (what technicians paste into the IFS work order) and PASS/FAIL."""
import models

LABEL_WIDTH = 32

# The fields and order of the legacy macro's output, as given in the project spec.
LEGACY_FIELDS = [
    "Product",
    "SerialNo",
    "Timestamp",
    "Firmware version",
    "LQI",
    "Calibration Approved",
    "Power and battery Approved",
    "Battery capacity",
    "Battery voltage",
    "Environmental Sensors Approved",
    "Humidity",
    "Temperature",
]

# A test PASSes only if every one of these is 1 (when the file has the column).
REQUIRED_APPROVALS = [
    "communication_approved",
    "calibration_approved",
    "power_approved",
    "environmental_approved",
]


def _block(label, value):
    return f"{label.ljust(LABEL_WIDTH)}:\n{value}"


def legacy_report(row):
    """The report in the legacy layout: padded label, colon, value on the next line."""
    data = dict(models.fields(row))
    return "\n\n".join(_block(name, data.get(name, "")) for name in LEGACY_FIELDS)


def full_report(row):
    """Every non-empty field of the source record, in file order, same layout."""
    return "\n\n".join(_block(n, v) for n, v in models.fields(row) if v != "")


def is_pass(row):
    vals = [row[c] for c in REQUIRED_APPROVALS if row[c] is not None]
    return bool(vals) and all(v == 1 for v in vals)
