"""Independent maintenance requests for the pinned Glimmer Spark revision."""

# A failing acceptance test per change. The model sees the issue and test feedback,
# never the test source. Each ticket starts from the same unmodified snapshot.
JOBS = {
    "visible_device": (
        "Allow the CUDA device selector to have surrounding whitespace, e.g. ' 1 '. Still reject empty selectors, multiple indices and an ambiguous unset selection.",
        """
import hardware
s = '0, NVIDIA GB10, 12.1\\n1, NVIDIA RTX, 8.6'
assert hardware.select(s, ' 1 ').arch == '86'
assert hardware.select(s, '\\t0 ').spark
for bad in ('', ' ', None, '0,1', '0 1'):
    try: hardware.select(s, bad)
    except ValueError: pass
    else: raise AssertionError('invalid selection accepted')
""",
    ),
    "unary_minus": (
        "Support unary minus in the restricted expression interpreter. Apply it to the recursively evaluated operand. Keep logical negation and continue rejecting unary plus and bitwise inversion.",
        """
import ast,validate
def check(expr):
    return validate.expression(ast.parse(expr, mode='eval').body, {'x': 7})
assert check('-x') == -7
assert check('-min(4,x)') == -4
assert check('not -x') is False
assert check('--3') == 3
for op in ('+x','~x'):
    try: check(op)
    except ValueError: pass
    else: raise AssertionError('unsupported unary operator')
""",
    ),
    "duplicate_keys": (
        "The edit client accepts duplicate object keys in JSON array replies to --ask-json, losing information. Reject duplicates at all nesting depths with ValueError. Allow the same key in different objects.",
        """
import edit,json
def call(s):
    return edit.query_result({"message":{"content":s},"finish_reason":"stop"})
for data in ('[{"x":1,"x":2}]','[{"a":[{"k":1,"k":1}]}]'):
    try: call(data)
    except ValueError: pass
    else: raise AssertionError('duplicate key accepted')
assert json.loads(call('[{"x":1},{"x":2}]')) == [{"x":1},{"x":2}]
""",
    ),
    "report_rows": (
        "The terminal throughput report breaks on whitespace-only lines and older JSONL records missing the optional rows histogram. Skip blank lines and treat a missing histogram as empty. Keep rejecting malformed JSON.",
        """
import report,io,json,contextlib,pathlib
path=pathlib.Path('run.jsonl')
record=dict(task='rust',order=0,profile='reference',target='Q4',kv='f16',cost='',temp=0,seed=1,n=4,decode=42.5)
path.write_text('  \\n'+json.dumps(record)+'\\n\\t\\n')
buf=io.StringIO()
with contextlib.redirect_stdout(buf): report.report(path)
assert '42.5' in buf.getvalue()
path.write_text('{invalid')
try: report.report(path)
except json.JSONDecodeError: pass
else: raise AssertionError('malformed input ignored')
""",
    ),
    "line_endings": (
        "In the side-by-side benchmark viewer, compare lines ignoring CRLF vs LF. Keep the line indices correct for differences, preserve trailing blank lines and leave standalone carriage returns intact. Fix the Python comparison generator.",
        """
import compare_quality as view
assert view.diff('a\\r\\nb\\r\\n','a\\nb\\n') == [[],[]]
assert view.diff('a\\r\\nb','a\\nc') == [[1],[1]]
assert view.lines('x\\r\\n\\r\\n') == ['x','','']
assert view.lines('a\\rb') == ['a\\rb']
""",
    ),
    "blank_gpu_rows": (
        "Ignore whitespace-only rows in nvidia-smi CSV output during GPU discovery. Preserve quoted names containing commas. Reject malformed nonblank rows with ValueError.",
        """
import hardware
device=hardware.select('   \\n1, "Board, Rev 2", 8.6\\n \\t ')
assert device.name=='Board, Rev 2' and device.arch=='86'
for lines in ('1,missing','   ','1, bad, 8.6, extra'):
    try: hardware.select(lines)
    except ValueError: pass
    else: raise AssertionError('invalid row accepted')
""",
    ),
}
