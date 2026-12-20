from types import SimpleNamespace
from unittest.mock import DEFAULT

from _pytest.compat import num_mock_patch_args


class Ambiguous:
    def __eq__(self, other):
        raise ValueError("Ambiguous equality")


def count(value):
    item = SimpleNamespace(new=value, attribute_name=None)
    return num_mock_patch_args(SimpleNamespace(patchings=[item]))


assert count(DEFAULT) == 1
try:
    n = count(Ambiguous())
except ValueError as exc:
    raise AssertionError("Compared the replacement by value") from exc
assert n == 0
