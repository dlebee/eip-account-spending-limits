# Version E: any call can cancel

This branch is a proposal for discussion. It is [version D](./version-d.md) with one change, proposed in
[a review by douglasborthwick-cry](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/8).
Compare it with version D in the changes to [`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md).

## The change

In version D, cancelling a scheduled change of the savior or the guardian needed the same proof as naming a new one. In version E, any
call of the account can cancel, by naming the active address again, or the zero address if there is none. Naming anybody else is as
strict as before.

A cancellation puts nobody new in charge. Repeating the current limit already cancelled a change of the limit in the same way.

## What follows

- **One transaction is enough after a leak.** The account cancels the changes of the thief to its savior, guardian and limit, and
  disables the key with EIP-7851 last. The old key cannot schedule them again.
- **It works with existing wallet code**, which only has to make plain calls.
- **Somebody else can pay**, which helps when the thief has used up the allowance.
- **No event without a change.** Anyone can make a bridge call the system contract with the zero address. This does nothing, and no
  event suggests that the bridge opted in.

## Costs

- Whoever can make an account call the system contract, such as a session key, can keep cancelling changes that the owner wants,
  including the first registration. Once a savior is active, the same caller can already declare the account compromised.
- A wallet that disabled its key and cannot store an approval still cannot replace its savior or guardian.

## Status

The prototype implements version E on the [`version-e` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/version-d...version-e).
A test runs the case above: the thief has scheduled all three changes and used up the allowance, and one sponsored transaction of the
owner undoes it.
