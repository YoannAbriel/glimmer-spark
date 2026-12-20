from sympy import Max, symbols
from sympy.printing.mathematica import mathematica_code

out = mathematica_code(Max(symbols("price"), 7)).replace(" ", "")
assert out in {"Max[7,price]", "Max[price,7]"}, out
