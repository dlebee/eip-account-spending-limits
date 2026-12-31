# Audit of versions B to F

**This is an AI audit, not a review by a human security expert, and it does not replace one.** Each auditor is a fresh Claude agent
that did not write the code. Findings in the code were reproduced with a test before fixing them, findings in the text were checked by reading. The same AI
session that wrote version B made the fixes.

"Also in `main`" means that the published draft or its prototype has the same problem.

## Round 1

Auditors: two agents running Claude Opus 5.6. One read the specification, one the code at
[`687ac65`](https://github.com/dlebee/go-ethereum/commit/687ac65).

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 1 | Critical | A stranger can opt in any contract that makes calls chosen by its users, such as the bridge of a rollup. The stranger becomes its savior, waits 14 days, declares it compromised and takes all its ETH. Found by both agents. | yes | Fixed: contracts can only opt in while they are created |
| 2 | High | A change scheduled by a thief stays scheduled after the owner replaced the key | yes | Partly fixed: the first limit is refused while one is scheduled. Otherwise the owner has to cancel it, which the text now says |
| 3 | Low | The transaction pools accept transactions of limited senders without the gas for the spending record | yes | Fixed |
| 4 | Low | The pools keep transactions that a declaration or a used up allowance made invalid, and check fees one by one instead of together | yes | Fixed |
| 5 | Low | Gas estimates fail for limited accounts if a fee cap is given | yes | Fixed |
| 6 | Low | A limit removed long ago still costs 14200 gas per outflow | yes | Reduced to the two storage reads, 4200 gas |
| 7 | Info | `declareCompromisedBySig` hashes its message before charging gas | not determined | Gone: the function was removed after round 2 |

The specification agent also reported 3 medium, 4 low and 2 informational points. They led to clearer text about using several
chains, accounts that guard each other, and what to do after a key leaked. One stays partly open: the order of storage accesses and the
revert data are only defined by the reference implementation.

The code agent found no way to exceed the limit, or to stop the guardian or savior in time. It also ran 400 random blocks, 4984
transactions, one after another and in parallel. The results were identical.

## Round 2

Auditors: two new agents running Claude Mythos 5.2. One read the specification at `5b45f22`, one the code at
[`c49054d`](https://github.com/dlebee/go-ethereum/commit/c49054d). Both formed their own view before reading the report of round 1.

The code agent found nothing critical, high or medium. It could not exceed the limit, shorten the delay, stop the guardian or savior,
opt in an account of somebody else, or make sequential and parallel execution differ.

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 8 | High | The fix of finding 1 did not cover delegated accounts. Wallet code that lets a session key make calls without value could opt the account in, and the holder of that key could take everything 14 days later | yes | Fixed: the first savior and guardian need a transaction that the account itself sends to the system contract |
| 9 | High | The specification has no rules for the frame transactions of EIP-8141. Their fees and values would not be limited, and after a key replacement with EIP-8585 an account can only send such transactions | yes | Rules added to the text, untested, as geth has no frame transactions. The text forbids activation with EIP-8141 without them |
| 10 | Medium | A savior who also is the guardian has a standing authority over all ETH of the account, which a phishing site could obtain. The text did not say so | yes | Text: new section in the security considerations |
| 11 | Medium | Whether a contract opted in is not visible in its code, and the records outlast a contract destroyed in the transaction that created it | yes | Open, documented in the security considerations |
| 12 | Medium | Details that every client has to implement identically were missing: when the header is read, how "already changed" is decided, which keys and addresses become warm, the calldata floor | yes | Mostly fixed in the text. The order of storage accesses inside the system contract is still only defined by the reference implementation |
| 13 | Medium | A guardian can invalidate the pooled transactions of another account, and prepare many such accounts in advance | no | Text: nodes may hold fewer transactions for accounts with a savior |
| 14 | Low | Calls appear to succeed on a chain that activated the limits without deploying the system contract | yes | Fixed: they revert |
| 15 | Low | The blob pool kept transactions that a scheduled change of a limit made invalid | yes | Fixed |
| 16 | Low | The legacy pool checked fees together when accepting a transaction, but one by one after a new block | no | Fixed |
| 17 | Low | A contract created in the same transaction can burn its balance without a debit | yes | Text: stated as an exception |
| 18 | Low | With EIP-8141, anyone could opt in its `ENTRY_POINT` address | no | Fixed by the rule of finding 8 |
| 19 | Low | The warning about other chains did not cover the guardian. The savior cannot be changed after a declaration | yes | Text |
| 20 | Info | One error value stands for two different failures, and has no code for tracers. A check near the gas cap of a transaction has the wrong error label | yes | Open. No effect was found |

The table summarises 14 findings of the specification agent and 7 of the code agent.

## Round 3, version C

Following [a review on the forum](https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046/4), version C
removes `declareCompromisedBySig`. Finding 7 and the part of finding 10 about a signature without expiry no longer apply.

Auditor: one new agent running Claude Mythos 5.2, on the code at [`bdf5f56`](https://github.com/dlebee/go-ethereum/commit/bdf5f56) and
the specification at `c86510c`. It checked what changed since round 2. It found nothing critical or high, nothing left over from the
removed function, and no way around the rule of finding 8 for the first registration.

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 21 | Medium | The rule of finding 8 only covered the first savior and guardian. Once an account had named a savior, wallet code acting for a session key could replace it, also before it became active, and take everything 14 days later | yes | Fixed: an account with a key changes its savior and guardian only by its own transaction. Its code can still declare it compromised or set a limit of zero, which the text now says, and wallets must keep session keys away from the system contract |
| 22 | Medium | The rules for frame transactions were incomplete: writes in a static frame, which existing rules still apply, the constructor path, and the gas of the debits | yes | Partly fixed in the text. The gas is still open, and the text says the rules are incomplete |
| 23 | Low | Transactions arriving out of order were promoted past the cumulative fee check of finding 16 | no | Fixed |
| 24 | Low | The blob pool rechecked every sender with a scheduled change at every block | no | Fixed: only when the change took effect since the last block |
| 25 | Info | A constructor that runs calls chosen by whoever deploys the contract opts it in for them | yes | Text |
| 26 | Info | Wording: which calls revert without the system contract, when the account access is charged, and the gas of a declaration by the guardian | no | Text |
| 27 | Info | The pool drops transactions above the allowance instead of keeping them for later, although the allowance is restored | no | Open |

The fix of finding 21 was made after this round, and no auditor has checked it.

## Round 4, version D

Following another review on the forum, version D lets a contract approve its savior and guardian in its own storage, which replaces
the rule that it can only name them in its constructor.

Auditor: one new agent running Claude Mythos 5.2, on the code at [`7bfc97c`](https://github.com/dlebee/go-ethereum/commit/7bfc97c),
where the approval was in permanent storage. It found no way for somebody who never controlled a contract to pass the check, and no
fault in the gas or the block access list of the new read. Findings 1, 8 and 21 still hold.

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 28 | Medium | An approval in permanent storage stays behind. Whoever once controlled a contract could leave one, invisible in the system contract, for a stranger to use later. A contract unable to write the slot could not cancel | no | Fixed: the approval is in transient storage, and gone with the transaction |
| 29 | Medium | An account cannot disable its key and cancel a change of a thief in one transaction, and never if its wallet code cannot store the approval | no | Text: owners must not disable the key for such wallet code. Open as a question |
| 30 | Low | A contract that lets anyone delegate call any code, but checks its balance afterwards, was safe before and is not with this rule | no | Text. No such contract is known |
| 31 | Low | An approval written without a successful call could be used later by a session key | no | Fixed with finding 28 |
| 32 | Info | Repeating a call after the change took effect emitted a misleading event. The blob pool skipped a recheck after a reorganization to an earlier time | no | Fixed |

The change to transient storage was made after this round, and no auditor has checked it. With it, the rule that scheduling the same
address again changes nothing was removed, as nothing can be repeated in a later transaction.

## Round 5, an earlier draft of version F

Auditors: two agents running Claude Opus 5.6. They read a draft in which a fourth role, separate from the guardian, could confirm
every scheduled change. That draft was not published. Nothing critical or high was found. Its main finding was that a confirmation was
not tied to one scheduling: a confirmation prepared for a change that the owner then cancelled could be used when a thief scheduled
the same change again. The design was then simplified to the three roles of version F, where a confirmation names the time the change
was scheduled for, only a limit can be confirmed, and never its removal.

## Round 6, version F

Auditor: one agent running Claude Mythos 5.2, on the code at `ba72ee7` and the text of the same day. It found no way to break the rules
of the three roles in the system contract. It did not run the full test suite, the linter, the pools or parallel execution.

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 33 | Medium | A guardian scheduled by a thief survived the declaration and could not be cancelled anymore. It had no power in the system contract, but `guardianOf` would return it 14 days later, to tokens that consult it | no | Fixed: a declaration drops a scheduled guardian. Test and proof added |
| 34 | Medium | Two accounts that are each other's guardian: with the key of one, a thief declares the other compromised. That one can never pay a fee again, so it can no longer declare or lower the limit for the first | no | Text: users are warned. Not enforced, as a check would add cost to every declaration and could not detect longer chains of accounts |
| 35 | Low | The text said that only the account and one declaration can lower an allowance. The guardian can also lower the limit, any number of times | no | Text corrected |
| 36 | Low | The events do not tell whether the account or its guardian acted | no | Stated in the text. Open |
| 37 | Info | A confirmation also applies a scheduled limit with a lower amount and a faster refill, not only a higher amount | no | Wording corrected |
| 38 | Info | Three deliberate defects survived the proofs, two of them caught by the replay only | no | Properties added, all 28 defects now break a proof |

The fixes for this round were made after it. Round 7 checked them.

## Round 7, version F after the fixes

Auditor: one agent running Claude Mythos 5.2, on the code at `494e076`, which has the same content as the published `version-f`. It
was given 15 rules as the author states them, and checked each with 18 tests of its own, not with the existing ones: the three roles
and that they differ, who can name whom and when, what the guardian can and cannot do, that the savior can never declare, that the
limit is only turned off by the account after the delay, that a limit of zero is refused, that a declaration drops everything that is
scheduled and freezes the rest, that a change already due at the declaration counts, that receiving ETH never counts, what one stolen
key yields, the declaration in a transaction paid by another account, and the zero address for a missing role. All 15 hold. It also
checked that every read, write and log of the declaration is charged, and that running out of gas leaves all slots untouched.

It did not check the model and the proofs, the pools, parallel execution, frame transactions, the approval path for contracts, or the
existing tests.

| # | Severity | Finding | Also in `main` | Status |
| --- | --- | --- | --- | --- |
| 39 | Low | The text gave 156000 gas as the most a declaration costs. It is about 276000 when a savior and a guardian became active without a later write, as the declaration then stores both | no | Text corrected |
| 40 | Info | If the account cancels a confirmed limit and schedules the same one again in the same second, the same confirmation is accepted again. It yields the limit that was already confirmed, and matters only for a guardian contract that accepts signatures which can be replayed | no | Open |
| 41 | Info | With a stolen guardian key, a thief can keep the limit at one wei, so that the owner cannot replace the guardian. The only way out is the declaration in a transaction paid by another account, and the sweep by the savior | no | As designed. Stated in the text on the guardian |

## Known limits of the fixes

- Since version D, existing contract wallets can opt in if they can write the approval keys in their transient storage. Others still cannot.
- An account with a key cannot name or replace its savior and guardian with a sponsored transaction.
- A contract that opts in when created and also makes calls chosen by its users is still exposed.
- The pools do not recheck the gas of transactions they accepted before the sender set its first limit.
- Without a block access list, the blob pool notices a lower allowance only after the sender's next transaction. It always
  notices a declaration.

## Not covered

- EIP-8585 and EIP-8141, which geth does not implement. The rules for frame transactions were not checked by any test or auditor
- Activating the change on an existing database, snap sync, and the cost of the additional reads at the size of mainnet
