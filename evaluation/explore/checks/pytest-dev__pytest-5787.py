import json

from _pytest._code import ExceptionInfo
from _pytest.reports import TestReport

try:
    try:
        raise ValueError("inside-chain")
    except ValueError as cause:
        raise RuntimeError("outside-chain") from cause
except RuntimeError:
    detail = ExceptionInfo.from_current().getrepr()
report = TestReport(
    "test_dual", ("case.py", 0, "test_dual"), {}, "failed", detail, "call"
)
payload = json.dumps(report._to_json())
assert "RuntimeError: outside-chain" in payload
assert "ValueError: inside-chain" in payload
