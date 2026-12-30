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

## Options

| Option | Fixes 1 | Fixes 2 | Drawback |
| --- | --- | --- | --- |
| Refuse the signature if a keystore record exists | yes | no | Names one proposal, and new keys cannot sign |
| Accept what `ECRECOVER` accepts | yes | no | Relies on other proposals to update `ECRECOVER` |
| Old keys count for 14 more days | after 14 days | yes | Every way to change a key has to record when it happened |
| The savior may declare | no | yes | The savior can take everything at any time |
| A separate guardian may declare | no | yes | One more address to choose, two more slots |

Version B combines the second and the last option. They are independent, so either can be dropped.

## Open questions

1. Should a limit require a guardian, or only recommend one?
2. Is an address that can disable the account, but not take the funds, acceptable to users?
3. Should `declareCompromisedBySig` stay at all, once there is a guardian?
4. If an account returns to an earlier post-quantum key, a declaration signed with it counts again. Is a nonce needed?

## Status

The prototype implements version B on the [`version-b` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/account-spending-limits...version-b).
A test runs the attack above: without a reaction the thief takes everything, and with the guardian the savior recovers it.

EIP-8585 is not implemented in geth. Its effect on `ECRECOVER` was only simulated in a test.
