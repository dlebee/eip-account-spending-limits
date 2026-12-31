# Formal verification of account spending limits

| File | Purpose |
| --- | --- |
| `model.py` | The accounting and system contract rules, written once, for both proofs and replay |
| `prove.py` | 115 properties, proven with Z3 (4.13.0). Results in `proofs.txt`, queries are written to `smt/` |
| `prove.py --mutants` | 28 deliberate defects, each of which must break a proof. Results in `mutants.txt` |
| `replay.py` | Compares the model with transactions recorded from geth. Results in `replay.txt` |
| `AUDIT.md` | Findings of the AI audits, and what was done about them |

## Main theorem

Take any limited account and a thief who may call every function with any arguments, in any order, any number of times.
Let `t` be the seconds since the start, at most 14 days, with no earlier scheduled weakening taking effect in between. Then:

    stolen <= limit + limit * t / period        (fees included, refunds deducted)

Proven by induction: the invariant holds at the start (`init/thief`), every operation keeps it (`thief/*`), and it implies
the bound (`thief/conclusion`). There is no bound on values or on the number of steps.

## The guardian

The guardian can declare a limited account compromised whatever happened to its key, and nobody else can use this function. The
savior never can. A thief cannot replace the savior or the guardian within 14 days, again with no earlier scheduled change taking
effect in between. No address is ever both the savior and the guardian of an account (`roles/*`).

## What the guardian can and cannot do

The thief is assumed not to control the guardian. Only the active guardian can confirm or lower a limit. A confirmation applies
exactly the limit it names, of the scheduling it names, never removes the limit and changes nothing else (`confirm/*`). On its own
the guardian can only make the limit stricter (`guardian/only_lowers`). Whoever declares for an account cannot sweep it
(`guardian/never_sweeps`), and the savior can never declare (`savior/never_declares`). All invariants also hold after confirmations.

## What this does not prove

- **The Go code itself.** The proofs are about the model. The link is the replay: the same functions, run on numbers, match geth's
  result and all six storage slots on 16,000 randomized transactions. That is strong evidence, not a proof.
- **That every outflow is checked.** The places where geth lowers a balance were listed by hand and are covered by tests.
- Gas costs, reverts of call frames, block access lists, and the transaction pool.
- **That whoever calls for an account speaks for its owner.** The audit found a critical flaw of this kind: anyone could opt in
  contracts that make calls chosen by their users. The rule against it, on the code of the account, is tested but not modelled.
- Balances: a transfer can also fail because the account is empty.
- Dates after the year 36,000 (timestamps are stored in 40 bits).
- Z3 itself is trusted. The queries are standard SMT-LIB, so another solver can check them.

## Run

    python3 prove.py
    python3 prove.py --mutants
    (cd ../../go-ethereum && ACCOUNT_LIMITS_TRACE=$OLDPWD/traces.json go test ./core -run '^TestLimitTraces$' -count=1)
    python3 replay.py traces.json
