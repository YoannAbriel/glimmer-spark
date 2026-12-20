from sympy import I

zero = (1 + I) ** 2 - 2 * I
assert zero.simplify() == 0
assert zero.is_zero is not False
assert (1 + I).is_zero is False
