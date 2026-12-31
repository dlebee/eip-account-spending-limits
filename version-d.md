# Version D: existing contracts can opt in

This branch is a proposal for discussion. It is [version C](./version-c.md) with one change, proposed in
[the third review by douglasborthwick-cry](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/6).
Compare it with version C in the changes to [`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md).

## The change

In version C, a contract can only name its savior and guardian in its constructor. Existing contract wallets cannot use the feature.

In version D, a contract approves an address by writing it to a fixed key of its own transient storage, one key for the savior and one
for the guardian. It then makes the call in the same transaction. The system contract reads the key and refuses if it does not hold
that address.

A call does not show that a contract agrees, because its users can often choose its calls. They cannot choose what it stores.

| Account | How it names or replaces its savior and guardian |
| --- | --- |
| Has a key, with or without a delegation | A transaction that it sends to the system contract itself, as in version C |
| Contract, or account that disabled its key | It stores the address at its approval key, then makes the call |

## What follows

- **A bridge stays safe.** A stranger can make it call the system contract, but cannot make it write its transient storage.
- **Many existing wallets can opt in.** An upgradeable wallet can add the write. A multisig whose owners can approve a delegate call
  needs no upgrade.
- **Later changes need the approval too.** In version C, a session key able to make a contract wallet call the system contract could
  replace its savior and guardian. A plain call is no longer enough.
- **The constructor is no special case anymore.** It stores the approvals like any other code.
- **An empty key never counts.** The stored value starts with a byte of `0x01`, so a removal, with the zero address, differs from a
  key that was never written.
- **An approval lasts for one transaction.** The proposal in the review used permanent storage. An audit then found that whoever
  once controlled a contract could leave an approval behind, for a stranger to use years later. Transient storage is empty at the
  start of every transaction, so nothing stays behind, and nothing can be repeated to postpone a scheduled change.

## Costs

- A contract can now opt in long after it was deployed. Those who deposit into one have to keep checking its savior and guardian. A
  change is visible 14 days before it applies.
- A wallet that can neither be upgraded nor make a delegate call still has to move its funds to a new one.
- An account that disables its key can only cancel a change afterwards, and only if its wallet code can store the approval.
- A session key can still declare a wallet compromised, set its limit to zero or schedule the removal of its limit. Wallets have to
  keep such keys away from the system contract.

## Status

The prototype implements version D on the [`version-d` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/version-c...version-d).
Tests cover a contract with calls chosen by its users, a wallet whose owner approves through a delegate call, a constructor, a
delegated account, an approval left in permanent storage, and repeating an approved call in a later transaction.

An AI audit of version D is in [`formal/AUDIT.md`](./formal/AUDIT.md), as round 4. It is not a human audit, and the change to transient
storage was made after it.
