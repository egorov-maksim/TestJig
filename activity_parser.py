"""Parser for jig activity files (pipe-separated, one header line, one test per line).

Columns are looked up by *header name*, not position, so a jig whose file has
extra or reordered columns still parses correctly. Every record is kept: the
same wing tested five times gives five rows.
"""
import json

# header name -> (database column, converter)
def _text(v):
    return v.strip() or None


def _int(v):
    v = v.strip()
    try:
        return int(float(v))
    except ValueError:
        return None


def _real(v):
    v = v.strip()
    try:
        return float(v)
    except ValueError:
        return None


FIELD_MAP = {
    "Product": ("product", _text),
    "SerialNo": ("serial_no", lambda v: v.strip().upper() or None),
    "Timestamp": ("test_timestamp", _text),
    "MAC Address": ("mac_address", _text),
    "Firmware version": ("firmware_version", _text),
    "Communication Approved": ("communication_approved", _int),
    "LQI": ("lqi", _int),
    "Calibration Approved": ("calibration_approved", _int),
    "Power and battery Approved": ("power_approved", _int),
    "Charge current [mA]": ("charge_current", _real),
    "Current draw [mA]": ("current_draw", _real),
    "Battery capacity": ("battery_capacity", _int),
    "Battery voltage": ("battery_voltage", _real),
    "Return voltage": ("return_voltage", _real),
    "Environmental Sensors Approved": ("environmental_approved", _int),
    "Humidity": ("humidity", _int),
    "Temperature": ("temperature", _real),
}

REQUIRED = ("SerialNo", "Timestamp")


def parse_text(text, source_file, source_ip):
    """Parse a whole activity file.

    Returns ``(records, malformed, complete)``. ``complete`` is False when the
    final line looks cut off mid-write (no trailing newline and too few
    columns), so the caller should read the file again next time.
    """
    lines = text.lstrip("﻿").splitlines()
    lines = [ln for ln in lines if ln.strip()]
    if not lines or not lines[0].startswith("Product"):
        return [], len(lines), True

    header_line = lines[0]
    header = [h.strip() for h in header_line.split("|")]
    index = {}
    for i, name in enumerate(header):
        index.setdefault(name, i)  # "Free" repeats; first one wins, and is ignored
    if any(r not in index for r in REQUIRED):
        return [], len(lines) - 1, True

    records, malformed, complete = [], 0, True
    ends_with_newline = text.endswith("\n")
    for n, line in enumerate(lines[1:], start=1):
        parts = line.split("|")
        is_last = n == len(lines) - 1
        if len(parts) < len(header):
            malformed += 1
            if is_last and not ends_with_newline:
                complete = False
            continue
        rec = {
            "source_ip": source_ip,
            "source_file": source_file,
            "raw_header": header_line,
            "raw_record": line,
            "fields_json": json.dumps(
                [[h, parts[i].strip()] for i, h in enumerate(header) if h != "Free"]
            ),
        }
        for name, (col, conv) in FIELD_MAP.items():
            if name in index:
                rec[col] = conv(parts[index[name]])
        if not rec.get("serial_no") or not rec.get("test_timestamp"):
            malformed += 1
            continue
        records.append(rec)
    return records, malformed, complete
