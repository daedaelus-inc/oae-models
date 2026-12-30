#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DAEDAELUS, Inc.
"""
Two-phase commit between two parties on one link, with a third party who can repair it.

Alice asks, Bob promises, Alice decides, Bob confirms:

    Alice                          Bob
      | ---- CAN_YOU -------------> |      Bob promises, and holds the resource
      | <--- I_CAN ---------------- |      Alice decides
      | ---- LETS or LETS_NOT ----> |      Bob records the outcome
      | <--- DONE or DONE_NOT ----- |
      | ---- STILL_THERE ---------> |      both at rest; carries no obligation
      | <--- STILL_THERE ---------- |      Alice may open the next transaction

The link between Alice and Bob may lose a message, deliver it twice, deliver it late, or flip one bit.
Charlie has his own reliable line to each of them. He may step in at any moment.

This file defines the states and every step that can follow each state. check.py explores them all.
"""
from collections import namedtuple

# ---------------------------------------------------------------- messages
REST, CAN_YOU, I_CAN, LETS, LETS_NOT, DONE, DONE_NOT = (
    "REST", "CAN_YOU", "I_CAN", "LETS", "LETS_NOT", "DONE", "DONE_NOT")
STILL_THERE = REST                       # the message that says "I am at rest"

# Each kind of message carries a four-bit code. In FAR_CODES no single flipped bit turns one code into another.
FAR_CODES = {REST: 0b0000, CAN_YOU: 0b0011, I_CAN: 0b1100, LETS: 0b0101,
             LETS_NOT: 0b1010, DONE: 0b0110, DONE_NOT: 0b1001}
# In CLOSE_CODES some codes are one flipped bit apart. Kept to show what goes wrong.
CLOSE_CODES = {REST: 0, CAN_YOU: 1, I_CAN: 2, LETS: 4, LETS_NOT: 5, DONE: 6, DONE_NOT: 7}

COMMIT, OFF, CONFLICT = "commit", "called off", "conflict"

# ---------------------------------------------------------------- the two-bit word
# Each end keeps two bits, (mine, yours). A message carries the sender's word.
# Going forward: exchange the two bits, then flip mine. Going back undoes exactly that.
# The four words are all different, so an end can tell forward from back from anything else.
def exchange(word):
    return ((word & 1) << 1) | (word >> 1)

def forward(word):
    return exchange(word) ^ 0b10

def back(word):
    return exchange(word ^ 0b10)

# ---------------------------------------------------------------- states
End = namedtuple("End", "txn step word name mode")
#   txn   which transaction          step  what this end last did
#   word  its two bits               name  the name of the current life of the link
#   mode  running | frozen (Alice, by Charlie) | ready (Bob, told by Charlie) | finished
Message = namedtuple("Message", "to name txn code word")
Charlie = namedtuple("Charlie", "stage name alice_said bob_said visits_left")
#   stage away | asking | settling
State = namedtuple("State", "alice bob alice_log bob_log charlie wire faults")

AWAY = "away"; ASKING = "asking"; SETTLING = "settling"

Options = namedtuple("Options", "transactions max_faults visits codes new_name freeze honour_decision",
                     defaults=(2, 1, 1, FAR_CODES, True, True, True))
#   new_name         Charlie gives the link a new name, so messages from its old life are ignored
#   freeze           Charlie stops both ends from deciding or starting anything until he has finished
#   honour_decision  Charlie finishes a commit that Alice has decided (False: he undoes it; wrong on purpose)


def start(opt):
    word = forward(0)
    nothing = (None,) * opt.transactions
    return State(alice=End(0, CAN_YOU, word, 0, "running"), bob=End(-1, REST, 0, 0, "running"),
                 alice_log=nothing, bob_log=nothing,
                 charlie=Charlie(AWAY, None, None, None, opt.visits),
                 wire=frozenset({Message("Bob", 0, 0, opt.codes[CAN_YOU], word)}), faults=0)


def record(log, txn, outcome):
    if not 0 <= txn < len(log):
        return log
    value = outcome if log[txn] in (None, outcome) else CONFLICT
    return log[:txn] + (value,) + log[txn + 1:]


# ---------------------------------------------------------------- the rules at each end
# Each rule returns a list of (end, log) results. An empty list means: ignored, nothing changes.
# The same rules apply whether the word came over the link or was handed over by Charlie.

def alice_receives(alice, log, txn, kind, word, transactions):
    if word != forward(alice.word):
        return []
    new = alice._replace(word=forward(word))
    if txn == alice.txn and alice.step == CAN_YOU and kind == I_CAN:            # the decision
        return [(new._replace(step=LETS), record(log, txn, COMMIT)),
                (new._replace(step=LETS_NOT), record(log, txn, OFF))]
    if txn == alice.txn and (alice.step, kind) in ((LETS, DONE), (LETS_NOT, DONE_NOT)):
        return [(new._replace(step=REST), log)]
    if alice.step == REST and kind == STILL_THERE:
        if alice.txn + 1 < transactions:
            return [(new._replace(txn=alice.txn + 1, step=CAN_YOU), log)]
        return [(alice._replace(mode="finished"), log)]
    return []


def bob_receives(bob, log, txn, kind, word):
    if word != forward(bob.word):
        return []
    new = bob._replace(word=forward(word))
    if bob.step == REST and kind == CAN_YOU and 0 <= txn < len(log) and log[txn] is None:
        return [(new._replace(txn=txn, step=I_CAN), log)]                       # the promise
    if txn == bob.txn and bob.step == I_CAN and kind == LETS:
        return [(new._replace(step=DONE), record(log, txn, COMMIT))]
    if txn == bob.txn and bob.step == I_CAN and kind == LETS_NOT:
        return [(new._replace(step=DONE_NOT), record(log, txn, OFF))]
    if txn == bob.txn and bob.step in (DONE, DONE_NOT) and kind == STILL_THERE:
        return [(new._replace(step=REST), log)]
    return []


def step_back(end, log, word):
    """Undo this end's last step. Only Charlie asks for this."""
    if word != back(end.word):
        return []
    before = {CAN_YOU: REST, I_CAN: REST, LETS: CAN_YOU, LETS_NOT: CAN_YOU}.get(end.step)
    if before is None:
        return []
    if before == REST and log[end.txn] is None:
        log = record(log, end.txn, OFF)
    return [(end._replace(step=before, word=back(word)), log)]


# ---------------------------------------------------------------- everything that can happen next
def message_from(end, to, codes):
    return Message(to, end.name, end.txn, codes[end.step], end.word)


def deliver(state, message, wire, faults, opt):
    """The link delivers one message. A message from an earlier life of the link is ignored."""
    kind = {code: k for k, code in opt.codes.items()}.get(message.code)
    s = state._replace(wire=wire, faults=faults)
    end = s.alice if message.to == "Alice" else s.bob
    listening = end.mode in ("running", "finished") or (end.mode == "ready" and message.to == "Bob")
    results = []
    if message.name == end.name and listening and kind is not None:
        if message.to == "Alice":
            for a, log in alice_receives(end, s.alice_log, message.txn, kind, message.word, opt.transactions):
                out = set() if a.mode == "finished" else {message_from(a, "Bob", opt.codes)}
                results.append(s._replace(alice=a, alice_log=log, wire=wire | out))
        else:
            for b, log in bob_receives(end, s.bob_log, message.txn, kind, message.word):
                b = b._replace(mode="running")
                results.append(s._replace(bob=b, bob_log=log, wire=wire | {message_from(b, "Alice", opt.codes)}))
    return results or [s]


def link_steps(state, opt):
    out = []
    for m in state.wire:
        rest = state.wire - {m}
        out += deliver(state, m, rest, state.faults, opt)                       # delivered
        if state.faults < opt.max_faults:
            f = state.faults + 1
            out.append(state._replace(wire=rest, faults=f))                     # lost
            out += deliver(state, m, state.wire, f, opt)                        # delivered, and will come again
            for bit in range(4):                                                # one bit flipped in the code
                out.append(state._replace(wire=rest | {m._replace(code=m.code ^ (1 << bit))}, faults=f))
            for bit in range(2):                                                # one bit flipped in the word
                out.append(state._replace(wire=rest | {m._replace(word=m.word ^ (1 << bit))}, faults=f))
    return out                       # "late" needs no rule: messages on the wire may be delivered in any order


# What the two ends may truthfully report, when one of them is a step ahead of the other: (ahead, behind).
CONSISTENT = {"Alice": {(CAN_YOU, REST), (LETS, I_CAN), (LETS_NOT, I_CAN), (REST, DONE), (REST, DONE_NOT)},
              "Bob": {(I_CAN, CAN_YOU), (DONE, LETS), (DONE_NOT, LETS_NOT), (REST, REST)}}


def who_is_ahead(a, b):
    if a.word == forward(b.word) and (a.step, b.step) in CONSISTENT["Alice"]:
        return "Alice"
    if b.word == forward(a.word) and (b.step, a.step) in CONSISTENT["Bob"]:
        return "Bob"
    return None


def charlie_is_stuck(state):
    c = state.charlie
    return c.stage == SETTLING and who_is_ahead(c.alice_said, c.bob_said) is None


def charlie_steps(state, opt):
    c, a, b = state.charlie, state.alice, state.bob
    said = lambda end: End(end.txn, end.step, end.word, None, None)

    if c.stage == AWAY:
        if not c.visits_left:
            return []
        name = opt.visits - c.visits_left + 1
        return [state._replace(charlie=Charlie(ASKING, name, None, None, c.visits_left - 1))]

    if c.stage == ASKING:
        # "That call is over. Ignore anything still arriving from it, decide nothing until I come back,
        #  and say where you had got to." Closing and answering are one step at each end.
        out = []
        if c.alice_said is None:
            closed = a._replace(name=c.name if opt.new_name else a.name, mode="frozen" if opt.freeze else "running")
            out.append(state._replace(alice=closed, charlie=c._replace(alice_said=said(a))))
        if c.bob_said is None:
            closed = b._replace(name=c.name if opt.new_name else b.name, mode="ready" if opt.freeze else "running")
            out.append(state._replace(bob=closed, charlie=c._replace(bob_said=said(b))))
        if c.alice_said and c.bob_said:                                         # only when BOTH have answered
            out.append(state._replace(charlie=c._replace(stage=SETTLING)))
        return out

    # SETTLING. He works from what they told him, moves one end by one step at a time, and hears the answer.
    ahead = who_is_ahead(c.alice_said, c.bob_said)
    if ahead is None:
        return []                                                               # he stops rather than guess
    front, behind = (c.alice_said, c.bob_said) if ahead == "Alice" else (c.bob_said, c.alice_said)

    if (front.step, behind.step) == (REST, REST):                               # settled: let Alice go on
        out = []
        for new, log in alice_receives(a._replace(mode="running"), state.alice_log, front.txn, STILL_THERE,
                                       front.word, opt.transactions):
            sent = set() if new.mode == "finished" else {message_from(new, "Bob", opt.codes)}
            out.append(state._replace(alice=new, alice_log=log, wire=state.wire | sent,
                                      charlie=Charlie(AWAY, None, None, None, c.visits_left)))
        return out

    # The rule: if Alice has not decided to commit, call it off; if she has, finish it.
    undo = front.step in (CAN_YOU, I_CAN, LETS_NOT) or (front.step == LETS and not opt.honour_decision)
    mover = ahead if undo else ("Bob" if ahead == "Alice" else "Alice")
    end, log = (a, state.alice_log) if mover == "Alice" else (b, state.bob_log)
    if undo:
        results = step_back(end, log, behind.word)
    elif mover == "Alice":
        results = alice_receives(end, log, front.txn, front.step, front.word, opt.transactions)
    else:
        results = bob_receives(end, log, front.txn, front.step, front.word)
    out = []
    for new, new_log in results:
        if mover == "Alice":
            out.append(state._replace(alice=new, alice_log=new_log, charlie=c._replace(alice_said=said(new))))
        else:
            out.append(state._replace(bob=new, bob_log=new_log, charlie=c._replace(bob_said=said(new))))
    return out


def next_states(state, opt):
    return link_steps(state, opt) + charlie_steps(state, opt)


def finished(state):
    return (state.alice.mode == "finished" and state.alice.step == REST and state.bob.step == REST
            and state.bob.word == forward(state.alice.word) and None not in state.alice_log)
