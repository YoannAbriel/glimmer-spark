import subprocess
import sys
from pathlib import Path

test = Path("/tmp/test_skipped.py")
test.write_text("""import unittest
from pathlib import Path

@unittest.skip("deliberate")
class Example(unittest.TestCase):
    def tearDown(self):
        Path("/tmp/unexpected").touch()
    def test_skip(self):
        pass
""")
result = subprocess.run(
    [sys.executable, "-m", "pytest", "--pdb", "-q", str(test)],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.PIPE,
    check=False,
)
if result.returncode or b"1 skipped" not in result.stdout:
    raise RuntimeError("Failed to run the skipped test")
assert not Path("/tmp/unexpected").exists()
