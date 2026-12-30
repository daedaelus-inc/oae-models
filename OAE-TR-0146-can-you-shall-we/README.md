# Can You? Shall We? The checks behind OAE-TR-0146

The report explains two-phase commit as two questions in a row. *Can you?* Bob answers with a promise. *Shall we?* Alice decides. This folder holds the two models it relies on.

## Run it

```
python3 check.py        # up to 2 faults, then three versions with something removed: under a minute
python3 check.py 3      # up to 3 faults as well: about five minutes and 3 GB of memory
python3 lanes.py        # several transactions in one frame: seconds
python3 test_counts.py  # confirms that the results are the ones quoted here
```

Python 3.8 or later. No other packages.

## Where each claim in the report is checked

| The report says | Program | Result |
|---|---|---|
| With up to three faults on the line, the two never gave different answers | `check.py 3`, agreement | holds |
| Alice never committed without Bob's promise in hand | `check.py 3`, validity | holds |
| With up to two faults, every run finished | `check.py` | holds |
| With three, in 144 of about 5.8 million states Charlie could not reconcile the reports, and stopped | `check.py 3` | 144 of 5,799,818 |
| When he did not close the old call, they could disagree with no fault at all | `check.py`, "Charlie only asks" | agreement broken |
| Up to four transactions at a time, with up to four pieces lost, and no failure | `lanes.py` | holds |
| One "got it" on a frame that can arrive in part lets Alice commit to something Bob never received | `lanes.py` | broken |

`check.py` also tests that a recorded outcome never changes, that the next transaction does not open until the last is settled, and that no run can go on for ever.

## The model in `model.py`

- **Alice and Bob** share one link and run two transactions, one after the other.
- **Faults.** A message may be lost, delivered twice, delivered late, or have one bit flipped. Lateness is free: messages on the wire may arrive in any order. Every other fault counts toward the limit.
- **The two-bit word.** Each end keeps two bits, *mine* and *yours*. To go forward, exchange them and flip *mine*. Going back undoes exactly that. All four words differ, so an end can tell forward from back from anything else.
- **Charlie** has his own reliable line to each end and may step in at any moment, even when nothing is wrong. He closes the old call by giving the link a new name and stopping both ends. Each closes and reports in one step. Only when both have answered does he act. If Alice has not decided to commit, he calls it off; if she has, he finishes it. He moves one end by one step at a time.

## What it does not cover

- Charlie's own lines failing, Charlie himself failing, or two Charlies at once.
- An end losing its memory or its power.
- Damage to the name of the link or of a transaction, or two or more flipped bits in one message, except as two separate faults.
- Chains in which Alice decides one transaction and Bob decides the next.
- Timing. The model has no clock, so it says nothing about how long anything takes. "Every run finishes" means that no run can go on for ever, given a limited number of faults and that whatever can happen next eventually does.

## How far to trust it

The models were written twice. The versions here were written afresh for publication, by the same AI-assisted process as the first, and agree with the first versions state for state and step for step. That guards against slips in the code. It does not guard against a wrong assumption shared by both, so please look for one.

Three versions of the protocol with something removed are included because a check that cannot fail shows nothing. Each of them fails.

Prepared with AI assistance.
