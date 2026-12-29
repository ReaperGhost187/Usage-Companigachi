"""Usage Companigachi USB companion. No radio, account login or provisioning commands."""
from collections import Counter
import json
import re
import sys

if __package__:
    from . import hub
else:
    import hub


_MISSING = "Install USB support with python -m pip install pyserial."
_UNAVAILABLE = "Could not list USB devices. Check the USB driver and retry."
_UNPLUGGED = "Reconnect the selected display with a USB data cable and rescan."
_BUSY = "Close other serial monitors and reconnect the display."
_FIRMWARE = "Check the board and install the five-account Usage Companigachi firmware."
_WIFI = "This display uses a Wi-Fi hub. Select an unconfigured display."
_REJECTED = "No snapshot confirmation. Reconnect and try again."
_BAD_DATA = "Invalid usage data. Check the selected sources and retry."
_MAX_LINE = 2000  # Keep the entire message well below the firmware's 4096-byte RX buffer.
_SOURCES = {
    "claude1": {"claude-cli", "claude-usage"},
    "claude2": {"claude-cli", "claude-usage"},
    "gpt": {"codex-app-server"},
    "x": {"grok-usage"},
    "gemini": {"antigravity"},
}


def _driver():
    from serial import Serial
    from serial.tools.list_ports import comports
    return Serial, comports


def _devices(items, platform):
    """Select callout devices on macOS so tty aliases do not count twice."""
    if platform == "win32":
        pattern = r"COM[1-9][0-9]*"
    elif platform == "darwin":
        pattern = r"/dev/cu\.[A-Za-z0-9._+-]+"
    else:
        return {}
    candidates = []
    for item in items:
        port, serial = item.device, item.serial_number
        if not isinstance(port, str):
            continue
        if platform == "win32":
            port = port.upper()
        if re.fullmatch(pattern, port):
            candidates.append((port, serial, item.vid, item.pid))
    names = Counter(port for port, *_ in candidates)
    boards = [(serial, port) for port, serial, vid, pid in candidates
              if (vid, pid) == (0x1A86, 0x55D3) and isinstance(serial, str)
              and re.fullmatch(r"[A-Za-z0-9._+-]{1,128}", serial)]
    serials = Counter(serial.casefold() for serial, _ in boards)
    return {serial: port for serial, port in boards
            if serials[serial.casefold()] == 1 and names[port] == 1}


def _scan():
    if sys.platform not in ("win32", "darwin"):
        return "Use the USB companion on Windows or macOS.", {}
    try:
        _, comports = _driver()
        return "ok", _devices(comports(), sys.platform)
    except ImportError:
        return _MISSING, {}
    except Exception:
        return _UNAVAILABLE, {}


def availability() -> str:
    """Return a dependency or enumeration hint, even if no display is selected."""
    return _scan()[0]


def ports() -> dict[str, str]:
    """Return unique supported USB serial numbers and their current ports."""
    return _scan()[1]


def _encode(snapshot):
    # Rebuild a narrow message. A configuration object must never reach the board.
    if (type(snapshot) is not dict or set(snapshot) != {"schema", "now", "demo", "accounts"}
            or type(snapshot["schema"]) is not int or snapshot["schema"] != 1
            or snapshot["demo"] is not False or type(snapshot["now"]) is not int
            or not 0 < snapshot["now"] <= 4102444800):
        raise ValueError
    records = snapshot["accounts"]
    if type(records) is not dict or not set(hub.REQUIRED_ACCOUNTS) <= set(records) <= set(_SOURCES):
        raise ValueError
    clean = {}
    for slot, record in records.items():
        if record == hub.empty():
            if slot != "gemini":
                clean[slot] = hub.empty()
            continue
        if (type(record) is not dict or record.get("source") not in _SOURCES[slot]
                or type(record.get("observed_at")) is not int
                or not 0 < record["observed_at"] <= snapshot["now"]):
            raise ValueError
        normalized = hub.account_record(slot, record)
        if normalized != record or all(normalized[k]["used"] is None for k in ("session", "weekly")):
            raise ValueError
        clean[slot] = normalized
    data = {"schema": 1, "now": snapshot["now"], "demo": False, "accounts": clean}
    line = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    if len(line) > _MAX_LINE:
        raise ValueError
    return line


def _status(link):
    link.reset_input_buffer()
    if link.write(b"STATUS\n") != 7:
        return _BUSY
    header = link.read_until(b"\n", 128).rstrip(b"\r\n")
    if header.endswith(b"| Hub: configured"):
        return _WIFI
    if header != b"WiFi: offline | Hub: not configured":
        return _FIRMWARE
    # Match this sketch's response in order, including the fifth account.
    # Require at least one rendered frame so a failed LCD init cannot pass.
    for signature in (
        rb"Display: (awake|settings|asleep) card=-?\d+ auto=[01] cycle=\d+s sleep=\d+min "
        rb"backlight=\d+ frames=[1-9]\d* touch=(detected|unknown)",
        rb"Feed: (usb|demo) readings=[0-5] age=\d+s",
        rb"Accounts: shown=[1-5] hidden=0x[0-9A-F]+ menu=[01] gemini=-?\d+/-?\d+",
        rb"Memory: heap=\d+ minimum=\d+ psram=\d+",
        rb"Scene: (projects|classic) activity=\d+ work=0x[0-9A-F]+ shipped=0x[0-9A-F]+",
    ):
        line = link.read_until(b"\n", 160)
        if not line.endswith(b"\n") or not re.fullmatch(signature, line.rstrip(b"\r\n")):
            return _FIRMWARE
    return "ok"


def _exchange(serial_number, payload=None, cancelled=None):
    if cancelled is not None and cancelled.is_set():
        return "Sync cancelled."
    status, devices = _scan()
    if status != "ok":
        return status
    if not isinstance(serial_number, str) or serial_number not in devices:
        return _UNPLUGGED
    try:
        serial, _ = _driver()
        link = serial(port=None, baudrate=115200, timeout=1.2, write_timeout=1.5)
        try:
            link.port = devices[serial_number]
            link.rts = False
            link.dtr = False
            link.open()
            status = _status(link)
            if status != "ok" or payload is None:
                return status
            if cancelled is not None and cancelled.is_set():
                return "Sync cancelled."
            link.reset_input_buffer()
            if link.write(payload) != len(payload):
                return _REJECTED
            reply = link.read_until(b"\n", 96)
            return "ok" if reply in (b"Snapshot accepted\n", b"Snapshot accepted\r\n") else _REJECTED
        finally:
            link.close()
    except Exception:
        # Driver exceptions can contain device identifiers. Keep them local.
        return _BUSY


def probe(serial_number: str) -> str:
    """Identify the selected, unconfigured five-account display with STATUS."""
    return _exchange(serial_number)


def send(serial_number: str, snapshot: dict, cancelled=None) -> str:
    """Recheck the device on every write and wait for a positive acknowledgement."""
    try:
        payload = _encode(snapshot)
    except (TypeError, KeyError, ValueError, OverflowError):
        return _BAD_DATA
    return _exchange(serial_number, payload, cancelled)
