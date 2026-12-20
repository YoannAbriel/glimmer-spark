from docutils import nodes
from docutils.utils import new_document
from sphinx.builders.html.transforms import KeyboardTransform

for key, expected in [
    ("-", []),
    ("+", []),
    ("Shift-+", ["Shift", "+"]),
    ("Ctrl-x", ["Ctrl", "x"]),
]:
    doc = new_document("case")
    literal = nodes.literal("", key, classes=["kbd"])
    doc += literal
    KeyboardTransform(doc).run()
    keys = [n.astext() for n in literal.children if isinstance(n, nodes.literal)]
    assert literal.astext() == key and keys == expected, (key, keys)
