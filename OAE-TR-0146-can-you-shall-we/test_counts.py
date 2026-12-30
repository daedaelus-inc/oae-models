#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DAEDAELUS, Inc.
"""Confirm that the programs give the results quoted in README.md. Under a minute."""
import check
import lanes
from model import CLOSE_CODES, Options

for faults, states, steps in ((0, 538, 904), (1, 35745, 122958), (2, 554242, 2690263)):
    n, a, b, broken, ends = check.explore(Options(max_faults=faults, visits=faults + 1))
    assert (n, len(a)) == (states, steps), (n, len(a))
    assert not broken and set(ends) == {"finished"} and not check.has_cycle(n, a, b)

for wrong in (dict(max_faults=0, new_name=False, freeze=False), dict(visits=2, honour_decision=False),
              dict(visits=2, codes=CLOSE_CODES)):
    assert check.explore(Options(**wrong))[3]["agreement"], wrong

alone = lanes.explore(1, 2)[3]
for k, lost, states, endings in ((2, 2, 244, 144), (3, 3, 2728, 1728), (4, 4, 30736, 20736)):
    n, e, broken, visited = lanes.explore(k, lost)
    assert (n, e) == (states, endings) and not broken and visited <= alone
assert lanes.explore(2, 1, whole_frame=True)[2]
assert lanes.explore(2, 1, dependent="on arrival")[2]
assert not lanes.explore(3, 3, dependent="in order")[2]
assert check.has_cycle(2, [0, 1], [1, 0]) and not check.has_cycle(2, [0], [1])
print("All results are the ones quoted in README.md.")
