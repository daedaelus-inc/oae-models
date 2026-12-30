#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DAEDAELUS, Inc.
"""
Explore every state the model can reach, and check every step against these properties.

  agreement     Alice and Bob never record different outcomes, and Bob never commits unless Alice has
  validity      Alice decides to commit only while Bob is holding his promise for that same transaction
  permanence    an outcome, once recorded, never changes; Bob never drops a promise without an outcome
  isolation     Alice opens the next transaction only when the last is settled at both ends
                (or she called it off before Bob ever heard of it, and he holds no promise for it)
  no endless run    the graph of states has no cycle
  every run ends finished    both at rest, agreeing, nothing left undecided

Usage:   python3 check.py            up to 2 faults, then the versions with something removed (about a minute)
         python3 check.py 3          up to 3 faults as well (about five minutes and 3 GB of memory)
"""
import sys
import time
from array import array
from collections import Counter, deque

from model import (CLOSE_CODES, COMMIT, CONFLICT, I_CAN, OFF, Options, charlie_is_stuck, finished, next_states, start)


def disagreement(s):
    return any((a and b and a != b) or (b == COMMIT and a != COMMIT) or CONFLICT in (a, b)
               for a, b in zip(s.alice_log, s.bob_log))


def check_step(s, r, broken):
    """Compare a state with one that follows it."""
    for t, (old, new) in enumerate(zip(s.alice_log, r.alice_log)):
        if old != new:
            if old is not None:
                broken["permanence"] += 1
            elif new == COMMIT and not (s.bob.txn == t and s.bob.step == I_CAN):
                broken["validity"] += 1
    for old, new in zip(s.bob_log, r.bob_log):
        if old is not None and old != new:
            broken["permanence"] += 1
    if s.bob.step == I_CAN and r.bob.step != I_CAN and r.bob_log[s.bob.txn] is None:
        broken["permanence"] += 1
    if r.alice.txn > s.alice.txn:
        t = s.alice.txn
        promised = s.bob.txn == t and s.bob.step == I_CAN
        never_heard = s.alice_log[t] == OFF and s.bob_log[t] is None and not promised
        if not never_heard and (s.alice_log[t] is None or s.alice_log[t] != s.bob_log[t]):
            broken["isolation"] += 1


def explore(opt):
    first = start(opt)
    number = {first: 0}
    queue = deque([first])
    came_from, went_to = array("I"), array("I")
    broken, ends = Counter(), Counter()
    while queue:
        s = queue.popleft()
        if disagreement(s):
            broken["agreement"] += 1
            continue                                            # already wrong: no need to look further
        if charlie_is_stuck(s):
            ends["Charlie cannot reconcile the two reports, and stops"] += 1
            continue
        following = next_states(s, opt)
        if not following:
            ends["finished" if finished(s) else "stopped, not finished"] += 1
        for r in following:
            check_step(s, r, broken)
            if r not in number:
                number[r] = len(number)
                queue.append(r)
            came_from.append(number[s])
            went_to.append(number[r])
    n = len(number)
    number.clear()
    return n, came_from, went_to, broken, ends


def has_cycle(n, came_from, went_to):
    """Remove states that nothing leads to, over and over. Anything left over lies on or after a cycle."""
    incoming, begin = array("I", bytes(4 * n)), array("I", bytes(4 * (n + 1)))
    for x in went_to:
        incoming[x] += 1
    for x in came_from:
        begin[x + 1] += 1
    for i in range(n):
        begin[i + 1] += begin[i]
    place, target = array("I", begin), array("I", bytes(4 * len(went_to)))
    for x, y in zip(came_from, went_to):
        target[place[x]] = y
        place[x] += 1
    ready, removed = [i for i in range(n) if not incoming[i]], 0
    while ready:
        x = ready.pop()
        removed += 1
        for j in range(begin[x], begin[x + 1]):
            incoming[target[j]] -= 1
            if not incoming[target[j]]:
                ready.append(target[j])
    return removed != n


def report(title, **options):
    t = time.time()
    n, a, b, broken, ends = explore(Options(**options))
    print(f"\n{title}\n   {n:,} states, {len(a):,} steps ({time.time() - t:.0f} s)")
    for name in ("agreement", "validity", "permanence", "isolation"):
        print(f"   {name:12} {'holds' if not broken[name] else f'BROKEN ({broken[name]})'}")
    print(f"   {'no endless run':12} {'holds' if not has_cycle(n, a, b) else 'BROKEN'}")
    bad = {k: v for k, v in ends.items() if k != "finished"}
    print(f"   every run ends finished: {'holds' if not bad else 'NO: ' + ', '.join(f'{k} ({v})' for k, v in bad.items())}",
          flush=True)
    return n, dict(broken), dict(ends)


if __name__ == "__main__":
    most = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    print("THE PROTOCOL. Two transactions. Charlie may step in at any moment.")
    for f in range(most + 1):
        report(f"Up to {f} fault(s) on the link; Charlie may come {f + 1} time(s)", max_faults=f, visits=f + 1)
    print("\n\nWITH SOMETHING REMOVED. These should fail, and do.")
    report("Charlie only asks: no new name, no freeze. No faults at all", max_faults=0, new_name=False, freeze=False)
    report("Charlie undoes a commit that Alice has decided. 1 fault", visits=2, honour_decision=False)
    report("Message codes that are one flipped bit apart. 1 fault", visits=2, codes=CLOSE_CODES)
