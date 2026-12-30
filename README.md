# OAE Models

Models and checking code behind the Open Æthernet (OAE) technical reports. There is one folder for each report, so that anyone can rerun the checks a report relies on.

| Report | Folder | What it checks |
|---|---|---|
| OAE-TR-0146, *Can You? Shall We?* | [OAE-TR-0146-can-you-shall-we](OAE-TR-0146-can-you-shall-we/) | Two-phase commit on one link that can fail, repaired by a third party; and several at once in one frame |

Everything here is plain Python 3 with no other packages.

## What these checks are, and are not

Each program visits every state that a small model can reach and tests every step. Within the limits it states (how many transactions, how many faults), nothing is sampled and nothing is skipped. That finds real errors, but it is not a proof for larger cases, and a model is not a network.

## Licence

Code: Apache License 2.0. Documentation: CC BY 4.0. Copyright 2026 DAEDAELUS, Inc.
