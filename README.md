# Protocol-enforced account spending limits

A draft EIP with a formal model, a demo, and a [prototype in a fork of go-ethereum](https://github.com/dlebee/go-ethereum/tree/account-spending-limits)
([changes](https://github.com/ethereum/go-ethereum/compare/v1.17.12...dlebee:go-ethereum:account-spending-limits)). An account can opt in to a limit on how much ETH leaves it, enforced by the
protocol. Loosening the limit has a 14-day timelock, tightening it is immediate. An account can be declared compromised,
which stops all normal ETH transfers and lets a recovery address chosen in advance move what is left.

**This is a research prototype. It is not audited, not part of Ethereum, and not endorsed by the go-ethereum team. Do not use it
with real funds.** The code, the proofs and the draft were made with substantial help from an AI assistant and have not been
independently reviewed.

Background:

- [Asset-level spending limits and recovery](https://ethresear.ch/t/asset-level-spending-limits-and-recovery-should-rate-limiting-live-in-the-asset-rather-than-the-account/26205) on ethresear.ch
- [Should Ethereum Accounts Have Native Spending Limits?](https://medium.com/@dsylebee/should-ethereum-accounts-have-native-spending-limits-c32a01133090) on Medium

## Contents

| Path | What it is |
| --- | --- |
| [`eip-draft_account_spending_limits.md`](./eip-draft_account_spending_limits.md) | The draft EIP. Links to other EIPs only work in the EIPs repository |
| geth: [`core/accountsecurity`](https://github.com/dlebee/go-ethereum/tree/account-spending-limits/core/accountsecurity) | Storage layout and accounting |
| geth: [`core/vm/account_security.go`](https://github.com/dlebee/go-ethereum/blob/account-spending-limits/core/vm/account_security.go) | System contract and opcode checks |
| geth: [`core/state_transition.go`](https://github.com/dlebee/go-ethereum/blob/account-spending-limits/core/state_transition.go) | Fees |
| geth: [`core/account_limits_test.go`](https://github.com/dlebee/go-ethereum/blob/account-spending-limits/core/account_limits_test.go) | Tests |
| [`formal/`](./formal) | Formal model, proven with Z3 and compared with geth |
| [`demo/`](./demo) | Key theft on a local devnet, with and without the limit |

In the prototype, the feature is off unless `accountLimitsTime` is set in the chain configuration. No public network sets it.

## Try it

Clone this repository and the fork next to each other. The proofs need Python and Z3, the demo needs Foundry and Go.

    git clone https://github.com/dlebee/eip-account-spending-limits
    git clone --depth 1 -b account-spending-limits https://github.com/dlebee/go-ethereum

    (cd eip-account-spending-limits/formal && python3 prove.py)
    (cd go-ethereum && go test ./core -run 'TestLimit|TestCompromise|TestDeclare|TestThiefFuzz')
    (cd go-ethereum && go build -o build/bin/geth ./cmd/geth)
    python3 eip-account-spending-limits/demo/run.py

If the fork is elsewhere, set `GETH_DIR` for the demo.

## Known gaps

- No frame transactions (EIP-8141), and the official Ethereum state tests were not run.
- Performance was only measured with a small, cached state.
- The proofs are about a model, not the Go code. See [`formal/README.md`](./formal/README.md).
