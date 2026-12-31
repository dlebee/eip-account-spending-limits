# Version C: no declaration by signature

This branch is a proposal for discussion. It is [version B](./version-b.md) with two changes from
[the second review by douglasborthwick-cry](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/4).
Compare it with version B in the changes to [`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md).

## Changes

**1. `declareCompromisedBySig` is removed.** A guardian covers what the signature was for:

| Use of the signature | With a guardian |
| --- | --- |
| The owner cannot pay for the declaration | The guardian pays for its own transaction |
| Signed in advance and kept offline | The key of the guardian can be kept offline |
| Left with a monitoring service | The service can be the guardian, or hold a key of a guardian contract |

Without the signature, no rule is needed for which keys still count after a key was disabled or replaced. The dependency on
`ECRECOVER` is gone, as is a signature that never expires.

**2. The guardian should be a multisig or a contract.** Whoever obtains the key of a guardian can disable the account for good, and
replacing the guardian takes 14 days. With a multisig, one leaked key cannot declare, and keys can be replaced without changing the
address of the guardian.

## What is lost

A fallback for an owner whose guardian is lost or does not react, and who cannot pay for a transaction. Two things remain:

- A guardian contract can accept signatures under its own rules, with an expiry or a way to cancel.
- A delegated account can call `declareCompromised` through its code in a transaction that somebody else pays for.

Neither helps once a thief has disabled or replaced the key. The signature did not help then either.

## Open questions

1. Is there a safe way for existing contract wallets to opt in?
2. Is an address that can disable the account, but not take the funds, acceptable to users?

## Status

The prototype implements version C on the [`version-c` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/version-b...version-c).
All tests, the proofs and the demo were run again.

An AI audit of version C is in [`formal/AUDIT.md`](./formal/AUDIT.md), as round 3. It led to one more change: an account with a key
names and replaces its savior and guardian only with a transaction of its own, never through its wallet code. This is not a human
audit, and the last fix was not audited again.
