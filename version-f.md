# Version F: three roles

This branch is a proposal for discussion. It is [version E](./version-e.md) with a larger change, which came out of feedback that
large organizations cannot wait 14 days for every higher limit, and that the delay is only needed for changes an account makes alone.
Compare it with version E in the changes to [`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md).

It widens the scope of the proposal. It can be split off if that is preferred.

## The roles

| | Account (owner) | Guardian, optional | Savior, required |
| --- | --- | --- | --- |
| Spend | up to the limit | no | no |
| Lower the limit | at once | at once | no |
| Raise the limit | after 14 days | at once, but only the exact limit the account scheduled | no |
| Turn the limit off | after 14 days | no | no |
| Name a savior or guardian | after 14 days | no | no |
| Declare the account compromised | yes | yes | no |
| Collect the ETH of a compromised account | no | no | yes |

The account, its savior and its guardian are three different addresses, which the protocol enforces, also for what is scheduled.

## What changed since version E

- **The guardian is optional.** Before, a limit required one. Without a guardian the limit still bounds the loss for 14 days, but
  the owner races the thief with the same key, and loses if the thief disables that key.
- **The guardian can confirm a looser limit** that the account scheduled, meaning a higher amount or a faster refill, which then
  applies at once. It names the limit and the time it was scheduled for, so a
  confirmation cannot be used for another change, or for the same change scheduled again later.
- **The guardian can lower the limit** at once.
- **Nothing else can skip the delay.** Turning the limit off and naming a savior or guardian always take 14 days. The account and the
  guardian together can therefore raise the limit, but not redirect the funds or end the protection without notice.
- **Three different addresses.** Before, the guardian could be the savior, who could then take everything alone.
- **A savior can be replaced, not removed.**
- **A limit of zero cannot be set.** The limit is turned off by removing it.

The savior still cannot declare an account compromised, and declaring still moves no ETH: the savior collects in a second step.

## What a single stolen key gives a thief

| Stolen | Worst case |
| --- | --- |
| The account | The limit, until the guardian or the owner declares. Everything after 14 days without a reaction |
| The guardian | No ETH. The thief can lower the limit or declare, after which the ETH goes to the savior |
| The savior | Nothing |
| Any two | Everything |

## Costs

- More to set up and to keep apart: two more keys, which must not share devices or backups with the account.
- A stolen guardian key can end the account, although without a loss.
- A guardian asked by a thief to confirm a higher limit has to check with the owner another way.
- An account whose allowance is used up cannot pay for a transaction. The guardian pays for its own. Without one, a delegated account
  needs another account to pay, which is tested for the declaration.

## Audit

An AI audit of this version found nothing critical or high. Two medium findings: a guardian scheduled by a thief survived the
declaration and would have become visible to tokens, which is fixed, and two accounts that guard each other can be silenced with one
key, which the text now warns against. The protocol does not check for it, as that would add cost to every declaration and could not
catch longer chains. A second audit then checked 15 rules of this version with tests of its own and found all of them to hold. See [`formal/AUDIT.md`](./formal/AUDIT.md), rounds 6 and 7.

## Not included

- A rule that a pool holds only one transaction of a limited account at a time.
- Tokens. They can read `isCompromised`, `saviorOf` and `guardianOf`, and have to enforce a limit and a delay of their own.
- A declaration signed by the owner that anyone can submit. It was removed in version C and is still open for discussion.

## Status

The prototype implements version F on the [`version-f` branch of the geth fork](https://github.com/dlebee/go-ethereum/compare/version-e...version-f).
The formal model covers the three roles: 115 properties are proven, and 28 deliberate defects each break a proof. The model and the
prototype agree on 16000 randomized transactions.
