from pathlib import Path
from tempfile import TemporaryDirectory

from sphinx.cmd.build import main

with TemporaryDirectory() as temp:
    root = Path(temp)
    (root / "conf.py").write_text("project='Probe'\n")
    (root / "index.rst").write_text(
        "Details\n=======\n\n.. py:function:: sample(payload)\n\n   :param dict(str, str) payload: example\n"
    )
    if main(["-q", "-b", "text", temp, str(root / "build")]):
        raise RuntimeError("Sphinx failed to build")
    text = (root / "build/index.txt").read_text()
    assert "payload(dict(str,str))" in text.replace(" ", "").replace("*", ""), text
