"""Append-only audit with a verifiable link to all earlier lines, including legacy runs."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

AUDIT_FILE = "audit_log.jsonl"
SCAN_FILE = "local_runs/scans.jsonl"


def encode(record):
    return json.dumps(record, sort_keys=True, default=str, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def verify(path=AUDIT_FILE):
    path = Path(path)
    digest = hashlib.sha256()
    count = legacy = 0
    if path.exists():
        with path.open("rb") as source:
            for number, line in enumerate(source, 1):
                record = json.loads(line)
                if not line.endswith(b"\n"):
                    raise ValueError(f"Truncated audit line {number}")
                if "record_sha256" in record:
                    expected = record.pop("record_sha256")
                    if record.get("previous_sha256") != digest.hexdigest() or (
                            expected != hashlib.sha256(encode(record)).hexdigest()):
                        raise ValueError(f"Audit mismatch on line {number}")
                elif count != legacy:
                    raise ValueError(f"Missing audit hash on line {number}")
                else:
                    legacy += 1
                digest.update(line)
                count += 1
    return {"records": count, "legacy": legacy, "sha256": digest.hexdigest()}


def append_audit_record(record, path=AUDIT_FILE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    before = verify(path)
    payload = {**record, "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "previous_sha256": before["sha256"]}
    payload["record_sha256"] = hashlib.sha256(encode(payload)).hexdigest()
    with path.open("ab") as target:
        target.write(encode(payload) + b"\n")
        target.flush()
        os.fsync(target.fileno())


if __name__ == "__main__":
    for log in (AUDIT_FILE, SCAN_FILE):
        print(log, verify(log))
