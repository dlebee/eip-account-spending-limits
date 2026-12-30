# Audit of version B

**This is an AI audit, not a review by a human security expert, and it does not replace one.** Each auditor is a fresh Claude agent
that did not write the code. The findings were checked by reproducing them, then fixed by the same AI session that wrote version B.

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
| 7 | Info | `declareCompromisedBySig` hashes its message before charging gas | not determined | Open. About 1.6 µs per call, not a practical attack |

The specification agent also reported 3 medium, 4 low and 2 informational points. They led to clearer text about using several
chains, accounts that guard each other, and what to do after a key leaked. One stays partly open: the order of storage accesses and the
revert data are only defined by the reference implementation.

The code agent found no way to exceed the limit, or to stop the guardian or savior in time. It also ran 400 random blocks, 4984
transactions, one after another and in parallel. The results were identical.

## Known limits of the fixes

- Existing contract wallets, and accounts that already disabled their key, can no longer opt in.
- A contract that opts in when created and also makes calls chosen by its users is still exposed.
- The pools do not recheck the gas of transactions they accepted before the sender set its first limit.
- Without a block access list, the blob pool notices a lower allowance only after the sender's next transaction. It always
  notices a declaration.

## Not covered

- EIP-8585 and EIP-8141, which geth does not implement
- Activating the change on an existing database, snap sync, and the cost of the additional reads at the size of mainnet
