---
title: Protocol-Enforced Account Spending Limits
description: Opt-in limits on the ETH leaving an account, with a recovery address that takes over once the account is declared compromised
author: David Lebee (@dlebee)
discussions-to: https://ethereum-magicians.org/t/protocol-enforced-account-spending-limits/31046
status: Draft
type: Standards Track
category: Core
created: 2026-12-29
requires: 1559, 2780, 2929, 4844, 7702, 7708, 7928, 8037, 8038
---

## Abstract

An account can opt in to a limit on how much ETH may leave it over time. The protocol enforces the limit wherever a balance decreases: transaction value, `CALL`, `CREATE`, `CREATE2`, `SELFDESTRUCT` and transaction fees. The limit is a token bucket held in one storage slot of a system contract. Tightening a limit is immediate, loosening it takes 14 days. An account can be declared compromised, which irreversibly stops every ordinary outflow and lets a recovery address registered in advance, the savior, move the remaining funds. An account can also name a guardian. The guardian can make the declaration as well, so that a thief who races the owner or replaces the key cannot prevent it, can tighten the limit, and can make a higher limit scheduled by the account effective at once. It cannot move funds or name anybody. The account, its savior and its guardian are three different addresses. Accounts that do not opt in keep their current behavior.

## Motivation

A leaked key means the immediate loss of everything it controls. Existing defenses put a policy in the code of the account, which leaves two gaps for ETH:

- **The key outranks the policy.** The key of an [EIP-7702](./eip-7702.md) account can replace the delegation, and with it the policy that was meant to contain that key. [EIP-7851](./eip-7851.md) closes this gap by giving up the key altogether.
- **Fees are not covered.** Fees are taken before any account code runs. A thief can move a balance to a colluding block builder as priority fees.

Accounts that never adopt code have no protection at all.

Account code cannot close either gap while the key remains valid. What is missing is a bound on the loss that holds whoever controls the account, and a way to use the time it buys to recover the rest.

## Specification

The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD", "SHOULD NOT", "RECOMMENDED", "NOT RECOMMENDED", "MAY", and "OPTIONAL" in this document are to be interpreted as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174).

### Parameters

| Name                        | Value                                        |
| --------------------------- | -------------------------------------------- |
| `ACCOUNT_SECURITY_ADDRESS`  | `0x0000000000000000000000000000000000005EC5` (placeholder) |
| `ACCOUNT_SECURITY_CODE`     | `0xfe`                                       |
| `CHANGE_DELAY`              | `1209600` seconds (14 days)                  |
| `LIMITED_SENDER_GAS`        | `COLD_STORAGE_ACCESS + STORAGE_WRITE` (12100) |
| `SAVIOR_APPROVAL_KEY`       | `keccak256("accountsecurity.approval.savior") - 1`, which is `0xd36774300de0c615082572556d2bb958473e0884cd8660670efd5d76b899a56f` |
| `GUARDIAN_APPROVAL_KEY`     | `keccak256("accountsecurity.approval.guardian") - 1`, which is `0x585690e828ba2a3292ff1824c886048c184f35af563e19f7334b11d200f8c892` |

`COLD_STORAGE_ACCESS`, `WARM_ACCESS` and `STORAGE_WRITE` are defined in [EIP-8038](./eip-8038.md). `now` is the timestamp of the current block.

### State

The state is kept in the storage of `ACCOUNT_SECURITY_ADDRESS`. Field `f` of `account` is at the key `account || 0x0000000000000000000000 || f`, the address taking the first 20 bytes and `f` the last. Values are big-endian, packed from the most significant byte.

| Field | Name           | Layout                                                                              |
| ----- | -------------- | ----------------------------------------------------------------------------------- |
| 0     | header         | `flags: 8, period: 32, updated: 40, limit: 88, spent: 88`                            |
| 1     | pending limit  | `has_limit: 8, period: 32, effective_at: 40, limit: 88, zero: 88`                    |
| 2     | savior         | `zero: 96, savior: 160`                                                             |
| 3     | pending savior | `present: 8, zero: 24, effective_at: 64, savior: 160`                                |
| 4     | guardian       | `zero: 96, guardian: 160`                                                           |
| 5     | pending guardian | `present: 8, zero: 24, effective_at: 64, guardian: 160`                            |

The flags are `LIMITED = 1`, `COMPROMISED = 2` and `PENDING = 4`.

### Accounting

```python
def load(account) -> Header:
    h = decode(sload(header_key(account)))
    settle(h)
    if h.PENDING and not h.COMPROMISED:
        p = decode(sload(pending_limit_key(account)))
        if now >= p.effective_at:
            h.PENDING = False
            set_limit(h, p if p.has_limit else None)
    return h

def settle(h):
    if h.LIMITED and now > h.updated:
        restored = h.limit * (now - h.updated) // h.period
        h.spent = max(0, h.spent - restored)
        h.updated = now

def set_limit(h, new):
    if new is None:
        h.LIMITED, h.limit, h.period, h.updated, h.spent = False, 0, 0, 0, 0
    else:
        h.LIMITED, h.limit, h.period, h.updated = True, new.limit, new.period, now
        h.spent = min(h.spent, new.limit)

def available(h) -> int:
    if h.COMPROMISED:
        return 0
    return h.limit - h.spent if h.LIMITED else UNLIMITED

def debit(account, amount) -> bool:
    h = load(account)
    if amount == 0 or not (h.LIMITED or h.COMPROMISED):
        return True
    if amount > available(h):
        return False
    h.spent += amount
    sstore(header_key(account), encode(h))
    return True

def credit(account, amount):
    h = load(account)
    if h.LIMITED and h.spent > 0 and amount > 0:
        h.spent = max(0, h.spent - amount)
        sstore(header_key(account), encode(h))
```

For a constant limit, the ETH leaving an account within any `t` seconds is at most `limit + limit * t / period`.

### Value transfers

A transfer from an account to itself is exempt. So is a `SELFDESTRUCT` that names the executing contract itself, which burns the balance of a contract created in the same transaction. For every other transfer of a non-zero amount, `debit(from, amount)` is evaluated. If it returns `False`:

- `CALL` MUST behave as if the balance was insufficient: it pushes `0` and returns the forwarded gas.
- `CREATE` and `CREATE2` MUST behave as if the balance was insufficient, without incrementing the nonce.
- `SELFDESTRUCT` MUST halt exceptionally.
- For the value of a transaction, the top-level frame MUST fail like a `REVERT` with empty return data. The transaction is included, its nonce is used, and the gas used is paid for. This applies to calls and to contract creations.

The debit is part of the call frame and MUST be reverted along with it. Transfers of system calls and credits such as withdrawals and priority fees are not affected.

### Transaction fees

Let `limited` be whether the sender has `LIMITED` or `COMPROMISED` set according to `load` at the start of the transaction. If so:

1. The transaction is invalid if `gas_limit * max_fee_per_gas + blob_gas * max_fee_per_blob_gas` exceeds `available`. The fee caps are those of [EIP-1559](./eip-1559.md) and [EIP-4844](./eip-4844.md), and terms a transaction type does not have are zero.
2. The fee deducted in advance is recorded with `debit`, together with its deduction from the balance.
3. `LIMITED_SENDER_GAS` is added to the intrinsic gas of [EIP-2780](./eip-2780.md). The transaction is invalid if its gas limit does not cover the sum.
4. ETH returned for unused gas is recorded with `credit`.

`ACCOUNT_SECURITY_ADDRESS` is added to the `accessed_addresses` of every transaction. For every sender, whether limited or not, the header key is added to the `accessed_storage_keys` of [EIP-2929](./eip-2929.md), as is the pending limit key if `PENDING` was set in the stored header. No gas is charged for reading the pending limit slot of the sender. The intrinsic gas of senders without a limit does not change. `LIMITED_SENDER_GAS` is not added to the calldata floor of [EIP-7623](./eip-7623.md).

### Gas of value transferring opcodes

When `CALL`, `CREATE`, `CREATE2` or `SELFDESTRUCT` would move a non-zero amount to another account, the header slot of the executing account is read. This happens after the constant cost of the opcode was charged and before any other check or charge of the opcode, including memory expansion, account access, call depth and balance. It does not happen in a static context, where these opcodes fail. For `CALL`, it only happens if the gas remaining after the constant cost is at least `CALL_VALUE`, as defined in EIP-8038. With less, the opcode runs out of gas anyway.

If neither `LIMITED` nor `COMPROMISED` is set in the stored header, there is no additional charge. Otherwise the following is charged:

- the cost of accessing the header slot, `COLD_STORAGE_ACCESS` or `WARM_ACCESS`
- if `PENDING` is set in the stored header, the cost of accessing the pending limit slot
- if `LIMITED` is set and `COMPROMISED` is not, `STORAGE_WRITE`, unless the value of the header slot differs from its value at the start of the transaction, or a scheduled removal of the limit is effective

The slots charged for are added to `accessed_storage_keys`.

### Frame transactions

If [EIP-8141](./eip-8141.md) is active, the following applies to frame transactions. The reference implementation does not include them. These rules are untested and incomplete, and this proposal MUST NOT be activated together with EIP-8141 before they are complete. Without them, the fee of a frame transaction and the value of its frames would not be limited.

- When `APPROVE` collects `max_cost` from the payer, `debit(payer, max_cost)` is evaluated as part of `APPROVE`, which may write the header slot of the payer although the frame is static. If it returns `False`, `APPROVE` reverts the frame as it does for an insufficient balance. The debit is reverted together with the collection. `payer_refund` is recorded with `credit`.
- When a frame transfers a non-zero `frame.value` to a target other than `tx.sender`, `debit(tx.sender, frame.value)` is evaluated after the balance check. If it returns `False`, the frame reverts as it does for an insufficient balance.
- The rules for transaction fees above do not apply to frame transactions. The header key of `tx.sender` is still added to `accessed_storage_keys`.
- The first of the two conditions for naming a savior or a guardian is replaced: the call is accepted from a `SENDER` frame whose resolved target is `ACCOUNT_SECURITY_ADDRESS`, after a `VERIFY` frame whose resolved target is `tx.sender` executed the default code. This is the condition of [EIP-8585](./eip-8585.md) for setting a key. The other condition is unchanged. `ORIGIN` MUST NOT be used for this check, as it is the caller of the frame.
- Such a frame executes the interface natively. Frames of other modes with this target revert.
- Transaction pools check `tx.fees.max_fee` against what is available to the payer.

Still to be specified: the gas charged for the two debits and the pool it is taken from, given that `APPROVE` has no execution cost of its own, and whether an account whose code is `0xef0101 || DEFAULT_ACCOUNT` may name its first savior this way.

### Block access lists

Every slot read or written by the rules above MUST be recorded in the block access list of [EIP-7928](./eip-7928.md), whether or not gas was charged for it. This includes the header slot of every transaction sender, even if the transaction has no value, and the pending limit slot if `PENDING` was set in the header at the start of the transaction.

### System contract

`ACCOUNT_SECURITY_CODE` is deployed at `ACCOUNT_SECURITY_ADDRESS` before activation, with a transaction that has no known private key. From activation on, `CALL` and `STATICCALL` to the address, as well as transactions, execute the following interface natively. `DELEGATECALL`, `CALLCODE` and accounts delegating to the address execute the code, which halts. If the address has no code, `CALL`, `STATICCALL` and transactions to it revert.

```solidity
interface IAccountSecurity {
    event SpendingLimitSet(address indexed account, uint256 limit, uint64 period, uint256 effectiveAt);
    event CompromisedSaviorSet(address indexed account, address indexed savior, uint256 effectiveAt);
    event GuardianSet(address indexed account, address indexed guardian, uint256 effectiveAt);
    event Compromised(address indexed account, address indexed savior);
    event SaviorSweep(address indexed account, address indexed destination, uint256 amount);

    function setSpendingLimit(uint256 limit, uint64 period) external;
    function removeSpendingLimit() external;
    function setCompromisedSavior(address savior) external;
    function setGuardian(address guardian) external;
    function confirmSpendingLimit(address account, uint256 limit, uint64 period, uint256 effectiveAt) external;
    function lowerSpendingLimit(address account, uint256 limit, uint64 period) external;
    function declareCompromised() external;
    function declareCompromisedFor(address account) external;
    function saviorSweep(address account, address destination, uint256 amount) external returns (uint256);

    function isCompromised(address account) external view returns (bool);
    function saviorOf(address account) external view returns (address);
    function pendingSaviorOf(address account) external view returns (bool scheduled, address savior, uint256 effectiveAt);
    function guardianOf(address account) external view returns (address);
    function pendingGuardianOf(address account) external view returns (bool scheduled, address guardian, uint256 effectiveAt);
    function spendingLimitOf(address account) external view returns (bool limited, uint256 limit, uint64 period, uint256 available);
    function pendingLimitOf(address account) external view returns (bool scheduled, uint256 limit, uint64 period, uint256 effectiveAt);
}
```

Below, `account` is `msg.sender` unless it is a parameter. A failed condition reverts. All functions reject ETH, and those not marked `view` halt in a static context.

**`setSpendingLimit`** requires `0 < limit < 2**88`, `0 < period < 2**32`, and that the account is not compromised. A limit of zero cannot be set.

- If the account has no limit, it MUST have an active savior, and no scheduled change of the savior or the guardian. A guardian is optional. The limit applies immediately.
- If the account has a limit and `limit <= old.limit` and `limit * old.period <= old.limit * period`, the new limit applies immediately and `PENDING` is cleared. Repeating the current limit thereby cancels a scheduled change.
- Otherwise the change is scheduled for `now + CHANGE_DELAY`, replacing any change scheduled before.

**`removeSpendingLimit`** requires a limit on an account that is not compromised. The removal is scheduled in the same way, and always takes `CHANGE_DELAY`. It is the only way to turn the limit off. The event reports it with a limit and period of zero.

**`setCompromisedSavior`** requires that the account is not compromised, and that `savior` is neither the account itself, nor its active guardian, nor a guardian scheduled for it. An active savior can be replaced but not removed: the zero address is rejected if there is one. Naming the active savior, or the zero address if there is none, cancels a scheduled change. No event is emitted if none was scheduled. Any other address, including the first one, is scheduled for `now + CHANGE_DELAY`, replacing any change scheduled before.

A call that names the active savior, or the zero address if there is none, is accepted from every account. Any other call MUST be one of the following, and reverts otherwise:

- the top-level call of a transaction whose sender is the account
- a call by an account whose code is not an EIP-7702 delegation, and whose own transient storage ([EIP-1153](./eip-1153.md)) holds `0x01 || bytes11(0) || savior` at `SAVIOR_APPROVAL_KEY`

If the call names another address and is not the first of these, `WARM_ACCESS` is charged for reading the code. If the code is not an EIP-7702 delegation, `WARM_ACCESS` is charged again for reading the transient storage, as for `TLOAD`. Both are charged also if the call then reverts.

An account with a key therefore names its savior with that key. A contract, or an account that disabled its key, first stores the address in its own transient storage, in the same transaction. The leading byte tells the removal of a guardian, with the zero address, from a key that was never written.

**`setGuardian`** follows the same rules as `setCompromisedSavior`, for the guardian, including the conditions on the call, with `GUARDIAN_APPROVAL_KEY`. The guardian MUST NOT be the account, its active savior or a savior scheduled for it. Unlike the savior, the guardian is optional: the zero address removes an active guardian, which is scheduled like any other change.

Whether a savior or guardian is active or scheduled is judged at `now`, so an address that was replaced is free again.

**`confirmSpendingLimit`** requires that `msg.sender` is the active guardian of `account`, that the account is not compromised, and that a limit with exactly the given `limit` and `period` is scheduled for exactly `effectiveAt` and not yet effective. The limit then applies as if `effective_at` was `now`, and is no longer scheduled. The event is emitted again, with `now` as `effectiveAt`. A scheduled removal of the limit cannot be confirmed, and neither can a change of the savior or the guardian. Those always take `CHANGE_DELAY`.

**`lowerSpendingLimit`** requires that `msg.sender` is the active guardian of `account`, and that the account has a limit and is not compromised. The new limit MUST satisfy the conditions of `setSpendingLimit`, and `limit <= old.limit` and `limit * old.period <= old.limit * period`. It applies immediately and clears `PENDING`, as it does when the account tightens its own limit.

**`declareCompromised`** requires an active savior and an account that is not yet compromised. It sets `COMPROMISED`, and discards scheduled changes of the limit, the savior and the guardian that are not yet effective. There is no way back.

**`declareCompromisedFor`** does the same for `account`, and requires that `msg.sender` is its active guardian. The savior cannot make the declaration.

**`saviorSweep`** requires that `account` is compromised, `msg.sender` is its savior, and `destination` is another account. It moves `amount`, or the whole balance for `2**256 - 1`, without executing code at `destination`. The limit does not apply. The transfer log of [EIP-7708](./eip-7708.md) is emitted.

A scheduled savior or guardian becomes active at its `effective_at` without a further transaction. The slots are only updated when the role is set again, or by a declaration. After a declaration, `saviorOf` and `guardianOf` therefore keep returning those who were active when it was made.

`setSpendingLimit`, `removeSpendingLimit`, `confirmSpendingLimit` and `lowerSpendingLimit` emit `SpendingLimitSet` with the time the change takes effect. Both declarations emit `Compromised`, and a sweep emits `SaviorSweep`. The events do not tell whether the account or its guardian made the call.

Arguments are ABI-encoded. Additional calldata is ignored. The call reverts if calldata is too short or an address argument does not fit 160 bits. The order of storage accesses, and the revert data, are those of the reference implementation until this specification lists them.

Storage is metered like `SLOAD` and `SSTORE` under [EIP-8037](./eip-8037.md) and EIP-8038, but without refunds. Logs cost the same as the `LOG` opcodes. A sweep is charged an account access and `ACCOUNT_WRITE` for both accounts, and the state gas of a new account if `destination` is empty and the amount is not zero.

### Transaction pools

Nodes SHOULD reject a transaction if its maximum fee, together with those of the sender's other pending transactions, exceeds what is available to the sender at the head of the chain. They SHOULD drop the pooled transactions of an account that was declared compromised, as none of them can become valid again. Block builders MUST expect that pooled transactions of a limited sender become invalid as earlier ones use up the allowance.

## Rationale

### Protocol instead of account

Any policy in account code can be removed by whoever may change the code, and never sees fees. Only the protocol is in the path of every outflow.

One argument for asset-level limits does not carry over to ETH. A token allowance lets a contract take tokens without involving the owner's wallet, but ETH has no allowances. The case for ETH rests on delegation replacement, fees, and accounts without code.

### Relation to other proposals

EIP-7851 lets an account disable its key, after which wallet code can enforce a policy that the key cannot remove. This is the better tool for users willing to depend on their wallet code entirely. This proposal serves those who keep a key, and it still bounds the loss if the wallet code itself has a flaw.

### Fees count

Without this, a thief could move the whole balance to a colluding block builder. Validity uses the maximum fee, as the balance check does. The actual fee is what is recorded.

### Contracts approve in their own storage

Many contracts hold ETH for others and make calls that their users choose. The bridges of rollups do so for every withdrawal. Such a contract never agreed to anything, but `msg.sender` would be its address when a user makes it call the system contract. A stranger could name themselves its savior, wait for `CHANGE_DELAY`, declare it compromised and take everything.

A call by a contract therefore does not show that it agrees. What its users normally cannot choose is what it writes to its own storage, and no other contract can write there. A contract that stored an address at a fixed key has agreed to it. Upgradeable proxies rely on the same property for the slots of [ERC-1967](./eip-1967.md), and the keys here are derived in the same way, so that no mapping or array of a contract can reach them.

The approval is in transient storage, which is empty at the start of every transaction. An approval in permanent storage would stay behind. Whoever once controlled a contract, such as its deployer or an earlier implementation, could leave one for a stranger to use years later, and a contract unable to write the slot could not even cancel the change. A transient approval is gone with the transaction that used it. It also cannot be repeated later to postpone a scheduled change.

This lets existing contracts opt in. An upgradeable wallet can add the write in an upgrade, and a multisig whose owners can approve a delegate call can do so without one. A bridge stays safe: a stranger can make it call the system contract, but cannot make it write its transient storage. Nothing is executed for the check, which is one read. Asking the contract with [ERC-1271](./eip-1271.md) would bring signatures back, which a session key may be able to produce as well.

The same check applies to every later change, since whoever names both the savior and the guardian gets everything in the end. Cancelling a scheduled change is the exception. It puts nobody new in charge, so a plain call is enough, as it is for the limit. An owner whose key leaked can thus cancel everything a thief has scheduled and disable the key with EIP-7851 in one transaction, which somebody else can pay for, with wallet code that knows nothing about approvals.

The code of a delegated account is in the same position as a contract. A wallet may let a session key or a module make calls without value, and would thereby hand it the whole balance 14 days later. But such an account has a key, so more can be asked of it: its savior and guardian are only accepted from a transaction that it sends to the system contract itself. This excludes sponsored transactions for naming somebody new. For everything else, the code of an account that has opted in can act for it like its key.

### No bypass

There is no opcode or flag to send ETH without counting it. For an account with a key or a delegation, whoever holds the key chooses the code and would use the bypass. The same goes for a wallet that executes arbitrary calls, if the bypass can be reached by a call.

A contract whose code nobody can change is different, as only its own functions could use an exempt transfer. Such a contract does not need one, however: it can stay without a limit, or keep the funds that need no limit in a second contract that does not opt in. Whether that justifies an exemption for contracts with fixed code is left for discussion.

### Token bucket

A true rolling window needs a record of every transfer. A token bucket needs one slot. Its cost is that up to twice the limit can leave within one period, starting from a full bucket. A window that resets at fixed times has the same worst case.

### Loosening is delayed, tightening is not

A thief with the key can call every function the owner can. Loosening or removing the limit and replacing the savior or the guardian take 14 days and emit an event. Tightening the limit, cancelling a scheduled change and declaring are immediate. If the owner or the guardian reacts within that time, changes scheduled by the thief never take effect.

A new limit counts as tighter only if both the amount and the rate are no higher. Comparing the amount alone would let a thief shorten the period.

### Limits require a savior

Tightening at once has a downside: a thief can set a limit so low that the account cannot pay for any transaction. Without a savior that would hold the funds hostage. Since a limited account always has a savior, and a savior cannot be removed, they can be recovered. For the same reason, an account without a savior cannot be declared compromised.

A limit of zero is refused, since it serves no other purpose. This does not stop a thief, who can set a limit of one wei. What helps the owner is that the declaration does not depend on the allowance: the guardian pays for its own transaction, and a delegated account can make the call in a transaction that another account pays for.

A first limit is refused while a change of the savior or the guardian is scheduled. A thief may have scheduled it before the owner decided to protect the account, and the owner has to learn about it.

### Three roles

The account spends and changes its settings, with the delay. The savior receives the funds of a compromised account and can do nothing before that. The guardian can stop the account and tighten its limit, and never receives anything. No role alone can take the funds within `CHANGE_DELAY`: the account is held by the limit, the savior needs a declaration it cannot make, and the guardian can only send the funds to the savior.

For this to hold, the three have to be different addresses. A savior who is also the guardian could declare the account compromised and take everything. The check includes what is scheduled for the other role. It compares addresses only, so it cannot tell whether two addresses have the same owner. Keeping the keys apart is up to the user.

Any two of the three are enough to take everything. The roles are meant to be three keys of one owner that are kept in different places, or, for an organization, parties that do not share infrastructure.

### A guardian for the declaration

The time that the delay buys is worth nothing if nobody is able to use it. A thief can take that ability away from the owner: with EIP-7851 by disabling the key, and with [EIP-8585](./eip-8585.md) by replacing it. The owner's transactions do not count from then on. Even with a working key, the owner and the thief sign with the same nonces, so the thief can replace each transaction of the owner in the pool with one that pays more.

The guardian is an address registered in advance, and replacing it takes `CHANGE_DELAY` as well. It has a key and a nonce of its own, and pays its own fees. Whatever a thief does to the key or the allowance of the account, the guardian can still make the declaration. Since only an address is compared, this works for every signature scheme and for contracts.

The guardian is optional. Without one, the limit still bounds the loss for 14 days, and the owner can declare with the key of the account, racing the thief. If the thief disables that key, nobody can declare, and the limit is gone after `CHANGE_DELAY`. Accounts holding more than they can afford to lose SHOULD have a guardian.

The savior cannot declare. It would gain everything from doing so, and whoever obtained its key could take all funds of an account that is otherwise safe.

### The guardian instead of the delay

The delay protects an account from whoever took over its key or its code. It is needed because that party can do all that the owner can. If a second party, named in advance, agrees to a higher limit, waiting adds little. Organizations and users with a more secure setup would otherwise wait 14 days for every higher limit, or choose a limit too high to be useful.

The guardian only shortens the wait. It cannot start a change, so on its own it can never raise a limit. It names the exact limit it agrees to and the time it was scheduled for. A thief therefore cannot replace the change just before the confirmation, and a confirmation that was prepared for one scheduling cannot be used for a later one.

Only a higher limit can be confirmed. Turning the limit off, and naming a new savior or guardian, always take `CHANGE_DELAY`. A guardian able to confirm those could, together with the key of the account, replace the savior at once. Keeping them delayed means that even the account and the guardian together cannot redirect the funds or end the protection without 14 days of notice. They can raise the limit, which is why the guardian SHOULD be harder to compromise than the account.

The guardian can lower the limit on its own, at once. That can slow a thief down without ending the account, and lets an organization raise a limit for one payment and lower it again afterwards.

Only an address is compared. The guardian can be a multisig, an MPC or HSM setup behind one address, a contract with its own governance, or an account with a post-quantum key, so no types of guardians are needed.

Skipping the delay for accounts with more secure code, without a second party, would not be safe. As long as an account has a key, a thief can delegate it to other code, or disable the key in favor of code of the thief's choice. The account would look more secure than before, and lose the delay.

A delay chosen by each account was considered as well. A short one gives up most of the protection, and a guardian serves those who cannot wait without affecting the others.

### No declaration by signature

An earlier version let anyone relay a declaration signed by the key of the account. It served an owner who cannot pay for the declaration because a thief keeps the allowance used up, a declaration made in advance and kept offline, and one left with a monitoring service. A guardian covers each of these: it pays for its own transaction, its key can be kept offline, and the service can be the guardian or hold a key of a guardian contract.

The signature also had costs. It needed a rule for which keys still count after a key was disabled or replaced, which tied it to `ECRECOVER` and to every proposal that changes keys. It had no expiry. And a thief who replaces the key cancels it, so it could not replace the guardian anyway.

A guardian contract can still accept signatures under its own rules, with an expiry or a way to cancel. A delegated account can also call `declareCompromised` through its code in a transaction that somebody else pays for.

### One slot in a system contract

Everything enforcement needs is in one slot, whose key follows from the address. Accounts that did not opt in cost one read, limited accounts one more write. Storing a flag in the account itself would avoid the read, but changes the account encoding, which affects state sync and proofs.

The fixed location also matters for transaction pools. Validity depends on one slot, or two while a change is scheduled. Only the account itself can lower its allowance, by spending or with a change that it scheduled, except for its guardian, who can declare it compromised once and lower its limit. A payer shared by many senders of [EIP-8141](./eip-8141.md) transactions would need a bound of its own, as one declaration invalidates all their transactions. No code is executed for the check. This makes it a check similar to that of the balance, also for [EIP-8141](./eip-8141.md) frame transactions, where it would apply to the payer. The reference implementation does not cover frame transactions.

### Independence from signature schemes

Limits, the compromised state and sweeps depend on addresses only, not on how an account authorizes transactions. They need no change for post-quantum schemes, including those that EIP-8141 introduces. The guardian is compared by address too. No function of the system contract verifies a signature. With EIP-8141, an account can also call `declareCompromised` in a frame of its own while another account pays the fee.

### Use by tokens

Only ETH is protected by the protocol. A token can consult `isCompromised`, `saviorOf` and `guardianOf`, so that users register once instead of per token. `saviorOf` and `guardianOf` return the zero address if there is none. A token still has to enforce its own limit, keep the amounts in its own storage, and apply a delay of its own to changes of that limit.

### Cost

This proposal builds on the gas rules of the Glamsterdam upgrade. Since EIP-2780, the cost of a transfer depends on its value and recipient, so there is no single base cost. An account that did not opt in pays the same as without this proposal in every case, and a limited sender pays `LIMITED_SENDER_GAS` on top. Gas used in the reference implementation:

| Operation                                    | Without this EIP | Not opted in | Limited |
| -------------------------------------------- | ---------------- | ------------ | ------- |
| Transaction to itself                        | 12000            | 12000        | 24100   |
| Transaction without value                    | 15000            | 15000        | 27100   |
| Transfer to an existing account              | 21000            | 21000        | 33100   |
| Transfer to a delegated account              | 24000            | 24000        | 36100   |
| Transfer to a new account                    | 204600           | 204600       | 216700  |
| Example of a transfer by a delegated account | 30610            | 30610        | 42710   |

Registering a savior or a guardian costs about 130000 gas each, setting the first limit 138000, a declaration up to 276000, and a sweep 48000. The declaration costs most when a savior and a guardian became active without a later write, as it then stores both. All but the sweep are mostly state creation.

The work for clients was measured with a block of 1500 transfers from different senders. This is the worst case for the added read, as each transfer needs another one. Times are the median of three runs including the state root, without signature recovery, on an Apple M3 Pro with 51500 accounts on disk.

|                                    | Without this EIP | Not opted in | Limited |
| ---------------------------------- | ----- | ------------ | ------- |
| Sequential execution, per transfer | 10.8 µs | 12.3 µs (+14%) | 20.1 µs |
| Parallel execution, per transfer   | 7.2 µs  | 9.0 µs (7.4 to 9.6) | 12.6 µs |
| Block access list, per transfer    | 69 bytes | 102 bytes   | 142 bytes |

The state is small enough to be cached. The added read will cost more on mainnet, where measurements are still needed.

### No charge for accounts that did not opt in

The read happens for them as well, so leaving it out of the gas cost has to be safe. It is, because it always comes with an operation that is expensive already. The worst case for calls is a transaction that makes many contracts send ETH once each. This costs 12161 gas per contract and causes three reads from the state: the account, its code and the header. That is about 4000 gas per read, while a block of cold `SLOAD`s causes one per 2100 gas. A transaction costs at least 12000 gas, which also leaves more than 2100 for each account and slot it reads. The added read therefore does not raise the worst case of a block. It also stays within the size limit of block access lists, which allows one item per 2000 gas.

In a benchmark of this case with 1000 contracts, the difference in execution time was within the noise of the measurement. The block access list grew from 32 to 65 bytes per call.

Charging would make most ETH sent by contracts 2100 gas more expensive for users who gain nothing from it. It would also raise the intrinsic gas of every transaction, for which wallets commonly use fixed values.

## Backwards Compatibility

This change requires a hard fork. Accounts that do not opt in keep their gas costs. Contracts cannot be opted in by others. Those deployed before activation can only opt in if they are able to write the approval keys in their transient storage. Block access lists contain one more storage key for each transaction sender and each account sending ETH.

A contract holding ETH for others can opt in. Its transfers can then fail although its balance is sufficient. Contracts already have to handle failing transfers.

## Test Cases

For `account = 0x1111111111111111111111111111111111111111`, the header key is `0x1111111111111111111111111111111111111111000000000000000000000000`. With a limit of 1 ETH per 86400 seconds set at timestamp 1800000000:

| Action                        | Result  | Header |
| ----------------------------- | ------- | ------ |
| limit set                     |         | `0x0100015180006b49d2000000000de0b6b3a76400000000000000000000000000` |
| debit 0.6 ETH at 1800000000   | `True`  | `0x0100015180006b49d2000000000de0b6b3a76400000000000853a0d2313c0000` |
| debit 0.6 ETH at 1800000000   | `False` | unchanged |
| debit 0.6 ETH at 1800021600   | `True`  | `0x0100015180006b4a26600000000de0b6b3a76400000000000d2f13f7789f0000` |

## Reference Implementation

A prototype exists as a modification of go-ethereum v1.17.12. It is activated on top of the Bogota fork rules, which include those of Glamsterdam. It does not cover EIP-8141. It does not cover EIP-8585 either, which no rule of this proposal depends on.

### Devnet

Two accounts with 100 ETH each delegate to the same wallet, whose policy allows 1 ETH per day. One of them also has a protocol limit of 1 ETH per day. A thief with both keys overpays a fee, replaces the delegation, and sends out what it can.

|                                          | Wallet policy only | With protocol limit |
| ---------------------------------------- | ------------------ | ------------------- |
| 5 ETH through the wallet                 | refused            | refused             |
| Transaction with a maximum fee of 10 ETH | included           | invalid             |
| ETH lost within a minute                 | 98.99              | 0.99                |
| ETH recovered by the savior              | none               | 99.01               |

### Tests

The tests cover each outflow, each state transition, and the equivalence of sequential and parallel block execution. In 60 randomized runs, a thief holding the key took at most 99.9% of the bound given above. The guardian could make a declaration at the end of each run. Separate tests cover a thief who disables the key, with and without a guardian, and a declaration in a transaction paid by another account.

### Formal model

The accounting and the state transitions of the system contract were modelled, and the Z3 solver proves by induction, for all values and any number of steps, that:

- A thief using every function for up to 14 days takes at most `limit + limit * t / period`, fees included, provided that no weakening scheduled earlier takes effect in that time.
- The thief cannot replace the savior or the guardian in that time, provided that no replacement was scheduled earlier.
- No address is ever the savior and the guardian of the same account, also counting what is scheduled, and neither is the account itself.
- A guardian changes nothing that the account did not schedule, except for making the limit stricter, which also drops a scheduled change of the limit, and for the declaration. A confirmation applies exactly the limit it names, of the scheduling it names. It never removes the limit, and never changes a savior or guardian.
- Only the guardian can declare for an account. The savior never can, and whoever declares cannot sweep afterwards.
- A limited account always has an active savior, and an account that has a savior keeps having one. The state always permits a declaration, and the guardian can always make it.
- A stored limit is never zero.
- Once an account is compromised, no debit succeeds, nothing lifts the state, every change of a limit, savior or guardian is refused, and only its savior can sweep.
- Accounts that did not opt in are never refused a transfer by the limit.

The thief is assumed not to control the savior or the guardian. The last claims also hold for a thief who disables or replaces the key.

The proofs are about the model and not the code. Both agree on the result and all six storage slots for 16000 randomized transactions. The model does not cover the conditions for opting in, gas, reverts of call frames, or whether every opcode performs the debit, which is left to the tests.

## Security Considerations

### What a thief can still do

- Take the available allowance at once and the restored amount from then on, until somebody declares the account compromised. After disabling or replacing the key, only the guardian can, and an account without a guardian is lost after `CHANGE_DELAY`. After 14 days without a reaction, the thief can remove the limit or replace the savior and the guardian. Opting in without monitoring the events only delays the loss. A thief who spends the allowance as it is restored also keeps the owner from paying for a transaction of their own. The owner then needs the guardian, or another account that pays for a transaction of a delegated account.
- Replace the owner's pending transactions with its own, as both sign with the same nonces. Without a guardian, the owner has to get one declaration included within `CHANGE_DELAY`, and nothing guarantees that.
- Declare the account compromised, or set a limit of one wei. This disables the account for good, but the funds go to the savior and not to the thief.
- Take all assets that do not consult the system contract, such as existing tokens. The thief also keeps any other authority of the account.

### A standing authority over the account

The savior and the guardian of an account can together take all its ETH at any time after `CHANGE_DELAY`, including ETH that arrives years later. Nothing comparable exists for ETH today. A phishing site that obtains the two registrations from an account that never used this feature gets what a token approval gives it for tokens, without any visible effect for 14 days. Wallets MUST present these calls as requests of the highest privilege, and SHOULD show the savior and the guardian of an account wherever they show its balance.

### Any two of the three

Each pair of roles is enough to take everything:

- The account and the guardian: schedule a higher limit and confirm it at once.
- The account and the savior: declare, then sweep.
- The guardian and the savior: declare, then sweep. The key of the account is not needed.

The protocol forces three different addresses and cannot see who holds their keys. The three MUST NOT share keys, devices or backups.

### Contracts that opted in

A contract can opt in at any time after it was deployed, if its code is able to write the approval keys in its transient storage, be it in its constructor, in an upgrade or through a delegate call. Those who deposit into a contract SHOULD check `saviorOf`, `guardianOf` and their pending counterparts for it, and keep doing so, as a change is announced `CHANGE_DELAY` before it applies. Block explorers SHOULD show them. The records also outlast the contract: if it is destroyed in the transaction that created it, and other code is later deployed at the same address with `CREATE2`, the savior and the guardian still apply to it.

A contract that opts in SHOULD NOT make calls to targets chosen by others, as they could then declare it compromised, set its limit to one wei or schedule the removal of its limit.

A contract that lets others choose what it writes to its transient storage, or which code it delegate calls, lets them name its savior and guardian. Most such contracts are under the control of those callers anyway. One that is not, for example because it checks its balance after the delegate call, loses its ETH to them `CHANGE_DELAY` later. No deployed contract of this kind is known to the author, and none was searched for on chain.

### Changes scheduled before a key was replaced

Disabling or replacing a leaked key does not cancel what a thief has scheduled with it. If the thief named addresses of its own as savior and guardian, it can take everything once both become active. After replacing a key, owners MUST check for scheduled changes of the limit, the savior and the guardian, and cancel them. Wallets SHOULD cancel first and disable the key with EIP-7851 last, in one transaction, so that the thief cannot schedule them again.

After disabling its key, an account can still cancel through plain calls of its code. But it can only name a new savior or guardian if that code is able to store the approval. Owners SHOULD NOT disable the key of an account that has opted in for wallet code that cannot, unless they can move to other code later. A savior or guardian that is lost could otherwise never be replaced.

Protection starts no earlier than `CHANGE_DELAY` after the savior was registered, and a guardian can act no earlier than `CHANGE_DELAY` after it was.

### The savior

Losing access to the savior turns a declaration into a permanent loss, and a thief can make the declaration. The guardian can make it as well, and could use this for extortion. The savior SHOULD be a multisig or a contract with its own recovery, and SHOULD be tested before relying on it. After a declaration the savior cannot be changed anymore. ETH that still arrives at the account, such as validator withdrawals, goes to whoever controls the savior then.

A leaked savior key does no harm on its own, as the savior cannot declare. The owner SHOULD replace the savior, which takes `CHANGE_DELAY`, and SHOULD NOT declare the account compromised before the new one is active.

### The guardian

A guardian can disable the account for good at any time, after which the funds go to the savior. It can also lower the limit until the account cannot pay for a transaction. Together, the guardian and the savior can take everything. The guardian SHOULD be independent of both the key of the account and the savior, and SHOULD monitor the events of the account. It has to act before a change scheduled by a thief takes effect. A guardian that is lost or does not react leaves the account as it would be without one.

A thief with the key of the account can schedule a higher limit and ask the guardian to confirm it. A guardian MUST check a request against the intent of the owner through another channel before confirming. Since a confirmed limit is what a thief could take, owners SHOULD have it lowered again once it is no longer needed.

Whoever obtains the key of the guardian can disable the account for good or lower its limit, but cannot raise the limit or take anything. Replacing the guardian takes `CHANGE_DELAY`. The guardian SHOULD therefore be harder to compromise than the account it guards, for example a multisig or another quorum, like the savior. A single leaked key then cannot declare, and keys can be replaced without changing the address of the guardian.

Neither the guardian nor the savior SHOULD be an account with a limit, a savior or a guardian of its own. Whoever can declare such an account compromised, or use up its allowance, stops it from paying fees, and it can then no longer act for the accounts that rely on it. In particular, two accounts MUST NOT be each other's guardian: with the key of one, a thief declares the other compromised and has silenced its own guardian. A guardian that is a contract is not affected in this way, as its signers pay. They SHOULD NOT share keys, devices or backups with the account.

### Several chains

Limits, saviors, guardians and declarations apply to one chain. So does replacing a key with EIP-8585, and the old key keeps its authority on every other chain. A savior or guardian that is a contract may not exist at the same address elsewhere, or belong to somebody else. Registering the same addresses on another chain can hand the account to a stranger there.

### Quantum computers

An attacker able to derive secp256k1 keys from public keys is a thief in the sense above, and is bound by the limit in the same way. However, the attacker can also declare the account compromised, and take everything at once if the savior's key can be derived as well. After a move to another key with EIP-8585, the old key can no longer declare. The key of a guardian needs the same care as that of the account. The savior SHOULD therefore be a contract verifying a post-quantum signature, or at least an address whose public key was never revealed. Sending the sweep reveals it, so such an address SHOULD move all funds in a single transaction.

A limit buys time and does not replace the migration to a post-quantum scheme.

### Limits that are too low

An account whose limit does not cover the maximum fee cannot send transactions, and raising the limit takes one. Wallets SHOULD warn about limits that would not cover fees at times of high demand. A delegated account can still make every call but the naming of a savior or guardian in a transaction that another account pays for, which does not count against its limit. A contract account is in that position by nature, as one of its signers or a paymaster pays.

### Exhaustion by others

If others can make an account send ETH, as with most contracts, they can use up its allowance and block everyone else until it is restored. Vaults, pools, bridges and other contracts holding ETH for several users therefore SHOULD NOT opt in by default.

If such a contract opts in anyway, its limit SHOULD be well above the outflow expected at its busiest, so that it only stops an unusual drain. Raising a limit that turns out too low takes `CHANGE_DELAY`. The savior also matters more here: once the contract is declared compromised, all withdrawals stop and the savior can move the funds of every user.

### Transaction pools

A limited sender can invalidate its own pooled transactions by spending the allowance. This is already possible with the balance, and the same per-sender bounds on pooled transactions apply. A declaration invalidates them all, as can a guardian that lowers the limit, and one transaction of a guardian contract can do so for many accounts. Each account can only be declared once, and setting it up takes `CHANGE_DELAY`, but accounts can be prepared in advance. Nodes MAY therefore hold fewer transactions for accounts with a savior, and treat their blob transactions more strictly, as some do for delegated accounts. Bundlers of user operations are affected in the same way, as a prefund paid by a limited account fails after a declaration. A block builder skips the transactions that became invalid.

### Contracts with several users of one key

Any code that can make an account call arbitrary targets, such as a wallet with session keys, can also call the system contract in its name. It cannot name a savior or a guardian for an account that has a key. But once the account has opted in, it can declare the account compromised, which is immediate and permanent, set the limit to one wei, and schedule a removal of the limit. It cannot replace the savior or the guardian of a contract either, unless it can also make the contract write its approval keys. It can keep cancelling changes that the owner wants, including the first registration. Wallets MUST exclude `ACCOUNT_SECURITY_ADDRESS` from what such keys may call.

## Copyright

Copyright and related rights waived via [CC0](../LICENSE.md).
