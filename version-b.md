# Version B: declarations after a key was replaced

This branch is a proposal for discussion. The published draft is on `main`. Compare the two in the changes to
[`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md).

It responds to [the review by douglasborthwick-cry](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/2).

## Two problems

**1. A replaced key can still declare the account compromised.** This is the point of the review. EIP-8585 replaces a key without
changing the account's code, so the check in the draft does not notice. Whoever has the old key can disable the account for good.

**2. A thief can take the declaration away from the owner.** This came up while checking the first point. The thief disables the stolen
key with EIP-7851, or replaces it. The owner can then no longer declare, neither by transaction nor by signature. The savior can only
act after a declaration. The thief schedules the removal of the limit, waits 14 days and takes everything.

The second problem exists in the draft on `main` with EIP-7851 alone. A test against the prototype confirms it: the thief took
99.9999 of 100 ETH. The rest was the fee the owner paid to set the limit.

Fixing only the first problem would open the second one for EIP-8585 too: today the old key of the owner still counts there.

## Two more problems, found by an audit

**3. A stranger can opt in contracts that make calls chosen by their users.** The bridges of rollups are an example. The stranger makes
the contract name them as its savior, waits 14 days, makes it declare itself compromised, and takes all its ETH. The draft on `main`
has this problem too. A test with a small contract of this kind confirms it.

In version B, a contract can only opt in while it is being created. An account with a key opts in with a transaction that it sends
to the system contract itself. A call made by its wallet code is not enough, as a session key could make that call. The drawbacks are
that existing contract wallets cannot use the feature, and that the first registration cannot be sponsored.

**4. Frame transactions are not covered.** The draft has no rules for the transactions of EIP-8141, so their fees and values would
not be limited. Version B adds rules to the text. They are untested, as geth does not have these transactions.

All findings are listed in [`formal/AUDIT.md`](./formal/AUDIT.md). It is an AI audit, and does not replace a human one.

## Options for the first two problems

| Option | Fixes 1 | Fixes 2 | Drawback |
| --- | --- | --- | --- |
| Refuse the signature if a keystore record exists | yes | no | Names one proposal, and new keys cannot sign |
| Accept what `ECRECOVER` accepts | yes | no | Relies on other proposals to update `ECRECOVER` |
| Old keys count for 14 more days | after 14 days | yes | Every way to change a key has to record when it happened |
| The savior may declare | no | yes | The savior can take everything at any time |
| A separate guardian may declare | no | yes | One more address to choose, two more slots |

Version B first combined the second and the last option. After [further review](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/4),
it now uses only the last one and removes `declareCompromisedBySig`. A guardian covers what the signature was for, and without the
signature no rule about old and new keys is needed at all. The first problem is gone with it.

What is lost is a fallback for an owner whose guardian is lost or does not react, and who cannot pay for a transaction. A delegated
account can still declare through its code in a transaction that somebody else pays for.

## Open questions

1. Should a limit require a guardian, or only recommend one?
2. Is an address that can disable the account, but not take the funds, acceptable to users?
3. Is there a safe way for existing contract wallets to opt in?

## Status

The prototype implements version B on the [`version-b` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/account-spending-limits...version-b).
A test runs the attack above: without a reaction the thief takes everything, and with the guardian the savior recovers it.
