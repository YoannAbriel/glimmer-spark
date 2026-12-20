#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .lab
c++ -std=c++17 -Wall -Wextra -Werror -I. tests/test_budget.cpp -o .lab/test_budget
.lab/test_budget
c++ -std=c++17 -Wall -Wextra -Werror -I. tests/test_copy.cpp -o .lab/test_copy
.lab/test_copy
python=python3
if [[ -x .lab/swenv/bin/python ]]; then python=.lab/swenv/bin/python; fi
"$python" -m unittest discover -q
if [[ -d .lab/build ]]; then
    cmake --build .lab/build --target test-tree test-tree-sampling -j 4
    export SPARK_TREE_COST=${SPARK_TREE_COST:-0.18,0.10,0.09}
    .lab/build/bin/test-tree 1 16 200 1
    .lab/build/bin/test-tree 2 32 200 0
    .lab/build/bin/test-tree 3 128 30 0 | tee .lab/linear.log
    grep -Eq '^tree logits vs one-by-one .*argmax diffs=0$' .lab/linear.log
    .lab/build/bin/test-tree-sampling "${TRIALS:-10000}" 16
fi
