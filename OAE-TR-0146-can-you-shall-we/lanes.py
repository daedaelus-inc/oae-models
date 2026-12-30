#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DAEDAELUS, Inc.
"""
Several two-phase commits at once, side by side in one frame.

Each transaction is a lane with its own slice of the frame, its own question and answer, its own two-bit
word and its own outcome. Any slices of any frame may be lost; a torn frame that loses several is one case.
When the link falls silent, Charlie settles each lane by itself: decided is finished, undecided is called off.
(How he does that safely is the subject of model.py; here it is taken as given.)

Two things are checked in every reachable state:
  agreement    no lane ends with different outcomes at the two ends
  projection   no lane is ever in a state that it could not have reached on its own
The second is why the first follows: a rule that is safe for one lane is safe for many.

Then two ways of breaking the independence of the lanes, to show that it matters.

Usage:   python3 lanes.py           (a few seconds)
"""
from collections import Counter, deque, namedtuple
from itertools import combinations, product

from model import (CAN_YOU, COMMIT, DONE, DONE_NOT, I_CAN, LETS, LETS_NOT, OFF, REST, STILL_THERE, forward)

Slice = namedtuple("Slice", "sender kind word")
Lane = namedtuple("Lane", "alice bob alice_log bob_log waiting alice_word bob_word")
#   waiting is the slice this lane will put in the sender's next frame, or None
NOT_ASKED, FINISHED = "not asked", "finished"
State = namedtuple("State", "lanes sender faults_left")

FIRST = Lane(CAN_YOU, NOT_ASKED, None, None, Slice("Alice", CAN_YOU, forward(0)), forward(0), 0)


def receive(lane):
    """The other end receives this lane's slice. Returns the lanes that can result."""
    sender, kind, word = lane.waiting
    if sender == "Alice":
        if word != forward(lane.bob_word):
            return []
        new = forward(word)
        def bob(step, log):
            return [lane._replace(bob=step, bob_log=log, bob_word=new, waiting=Slice("Bob", step, new))]
        if lane.bob == NOT_ASKED and kind == CAN_YOU:
            return bob(I_CAN, None)
        if lane.bob == I_CAN and kind == LETS:
            return bob(DONE, COMMIT)
        if lane.bob == I_CAN and kind == LETS_NOT:
            return bob(DONE_NOT, OFF)
        if lane.bob in (DONE, DONE_NOT) and kind == STILL_THERE:
            return bob(REST, lane.bob_log)
        return []
    if word != forward(lane.alice_word):
        return []
    new = forward(word)
    def alice(step, log):
        return lane._replace(alice=step, alice_log=log, alice_word=new, waiting=Slice("Alice", step, new))
    if lane.alice == CAN_YOU and kind == I_CAN:
        return [alice(LETS, COMMIT), alice(LETS_NOT, OFF)]
    if (lane.alice, kind) in ((LETS, DONE), (LETS_NOT, DONE_NOT)):
        return [alice(REST, lane.alice_log)]
    if lane.alice == REST and kind == STILL_THERE:
        return [lane._replace(alice=FINISHED, waiting=None)]
    return []


def silent(lane):
    return lane._replace(waiting=None)


def one_answer_for_the_frame(lane):
    """BROKEN ON PURPOSE. This lane's slice was lost, but the frame is answered as a whole, so it is answered too."""
    out = []
    for r in receive(lane):
        out.append(r._replace(bob=lane.bob, bob_log=lane.bob_log))
    return out or [silent(lane)]


def next_states(s, whole_frame, dependent):
    carried = [i for i, x in enumerate(s.lanes) if x.waiting and x.waiting.sender == s.sender]
    if not carried:
        return []
    other = "Bob" if s.sender == "Alice" else "Alice"
    out = []
    for k in range(min(s.faults_left, len(carried)) + 1):
        for lost in combinations(carried, k):
            choices = []
            for i, x in enumerate(s.lanes):
                if i not in carried:
                    choices.append([x])
                elif whole_frame and carried[0] in lost:
                    choices.append([silent(x)])                     # the frame's only arrow was lost: all refused
                elif i in lost:
                    choices.append(one_answer_for_the_frame(x) if whole_frame else [silent(x)])
                else:
                    choices.append(receive(x) or [silent(x)])
            for lanes in product(*choices):
                lanes = list(lanes)
                if dependent:
                    # Alice decides them all, so she never commits one without the one it depends on.
                    if any(lanes[i].alice_log == COMMIT and lanes[i - 1].alice_log != COMMIT
                           for i in range(1, len(lanes))):
                        continue
                    if dependent == "in order" and other == "Bob":
                        # Bob keeps a commit back until the one before it has been applied.
                        for i in range(1, len(lanes)):
                            if lanes[i].bob_log == COMMIT and lanes[i - 1].bob_log != COMMIT:
                                lanes[i] = silent(s.lanes[i])
                out.append(State(tuple(lanes), other, s.faults_left - k))
    return out


def settle(lane):
    """Charlie, on one lane."""
    if lane.alice == FINISHED:
        return lane
    outcome = lane.alice_log or OFF
    return lane._replace(alice_log=outcome, bob_log=outcome if lane.bob != NOT_ASKED else lane.bob_log)


def explore(lanes, faults, whole_frame=False, dependent=None):
    first = State((FIRST,) * lanes, "Alice", faults)
    seen, queue, broken, endings, visited = {first}, deque([first]), Counter(), 0, set()
    while queue:
        s = queue.popleft()
        visited.update((x.alice, x.bob, x.alice_log, x.bob_log) for x in s.lanes)
        if any((x.alice_log and x.bob_log and x.alice_log != x.bob_log)
               or (x.bob_log == COMMIT and x.alice_log != COMMIT) for x in s.lanes):
            broken["a lane ends differently at the two ends"] += 1
            continue
        if any(x.alice_log == COMMIT and x.bob == NOT_ASKED for x in s.lanes):
            broken["Alice committed something Bob never received"] += 1
            continue
        if dependent and any(s.lanes[i].bob_log == COMMIT and s.lanes[i - 1].bob_log != COMMIT
                             for i in range(1, lanes)):
            broken["Bob applied a transaction before the one it depends on"] += 1
            continue
        following = next_states(s, whole_frame, dependent)
        if not following:
            endings += 1
            for x in map(settle, s.lanes):
                if x.alice_log != x.bob_log and (x.alice_log, x.bob_log) != (OFF, None):
                    broken["a lane is left unsettled"] += 1
        for r in following:
            if r not in seen:
                seen.add(r)
                queue.append(r)
    return len(seen), endings, dict(broken), visited


if __name__ == "__main__":
    alone = explore(1, 2)[3]
    print("INDEPENDENT LANES")
    for lanes, faults in ((1, 2), (2, 2), (3, 2), (3, 3), (4, 2), (4, 4)):
        n, endings, broken, visited = explore(lanes, faults)
        print(f"   {lanes} lane(s), up to {faults} slices lost: {n:6,} states, {endings:6,} endings; "
              f"agreement {'holds' if not broken else broken}; projection {'holds' if visited <= alone else 'BROKEN'}")
    print("\nLANES THAT SHARE SOMETHING")
    for title, k in (("one answer for the whole frame, 1 slice lost", dict(lanes=2, faults=1, whole_frame=True)),
                     ("the second depends on the first, applied on arrival, 1 slice lost",
                      dict(lanes=2, faults=1, dependent="on arrival")),
                     ("the second depends on the first, applied in order, 2 slices lost",
                      dict(lanes=2, faults=2, dependent="in order")),
                     ("a chain of three, applied in order, 3 slices lost",
                      dict(lanes=3, faults=3, dependent="in order"))):
        n, endings, broken, _ = explore(**k)
        print(f"   {title}: {'holds' if not broken else 'BROKEN: ' + str(broken)}")
