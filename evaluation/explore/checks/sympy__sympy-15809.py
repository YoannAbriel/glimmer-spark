from sympy import Max, Min, oo

try:
    bounds = Min(), Max()
except ValueError as exc:
    raise AssertionError("Empty bounds rejected") from exc
assert bounds == (oo, -oo)
assert Min(2, 5) == 2 and Max(2, 5) == 5
