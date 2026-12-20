from types import SimpleNamespace

from sphinx.ext.viewcode import collect_pages

config = SimpleNamespace(viewcode_enable_epub=False, highlight_language="python")
env = SimpleNamespace(
    config=config, _viewcode_modules={"example": ("value = 3", {}, {}, "example")}
)
builder = SimpleNamespace(
    env=env,
    name="epub",
    format="html",
    config=config,
    highlighter=SimpleNamespace(
        highlight_block=lambda *a, **kw: "<pre>value = 3</pre>"
    ),
    get_relative_uri=lambda *args: "link",
    out_suffix=".xhtml",
)
app = SimpleNamespace(
    builder=builder, config=config, env=env, verbosity=0, outdir="/tmp"
)
app.emit_firstresult = lambda *args: None
assert next(collect_pages(app), None) is None
