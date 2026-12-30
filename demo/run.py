#!/usr/bin/env python3
"""Key-theft demo on a real node: runs the forked geth as a one-second devnet and
robs two identical accounts whose keys leaked. One relies on an account-level
wallet policy, the other also on the protocol limit. Writes results.json."""
import hashlib, json, os, shutil, subprocess, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
GETH = os.path.join(os.environ.get("GETH_DIR", os.path.join(HERE, "../../go-ethereum")), "build/bin/geth")
PORT, SYSTEM, ETH = 18545, "0x0000000000000000000000000000000000005EC5", 10**18
RPC = ["--rpc-url", f"http://127.0.0.1:{PORT}"]
MAX = 2**256 - 1


def sh(*args, check=True):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, cwd=HERE)
    if check and r.returncode:
        raise SystemExit(f"{args}\n{r.stdout}{r.stderr}")
    return r


class Account:
    def __init__(self, name):
        self.key = "0x" + hashlib.sha256(b"demo:" + name.encode()).hexdigest()  # throwaway devnet key
        self.addr = sh("cast", "wallet", "address", self.key).stdout.strip()


def send(who, to, *call, value=0, check=True, extra=()):
    r = sh("cast", "send", *RPC, "--private-key", who.key, "--value", value, "--json", *extra, to, *call, check=False)
    receipt = json.loads(r.stdout) if r.stdout.startswith("{") else None
    ok = bool(receipt) and receipt["status"] == "0x1"
    if check and not ok:
        raise SystemExit(f"send {call} failed\n{r.stdout}{r.stderr}")
    return ok, receipt, r.stderr.strip()


def call(to, sig, *args):
    return sh("cast", "call", *RPC, to, sig, *args).stdout.split()[0]


def balance(addr):
    return int(sh("cast", "balance", *RPC, addr).stdout)


def deploy(who, name):
    out = sh("forge", "create", *RPC, "--private-key", who.key, "--broadcast", "--json", f"src/{name}").stdout
    return json.loads(out[out.index("{"):])["deployedTo"]


def delegate(account, code, sponsor):
    nonce = sh("cast", "nonce", *RPC, account.addr).stdout.strip()
    auth = sh("cast", "wallet", "sign-auth", code, *RPC, "--private-key", account.key, "--nonce", nonce).stdout.strip()
    send(sponsor, sponsor.addr, extra=["--auth", auth])


def main():
    names = ["wallet_only", "protocol", "savior", "thief", "dapp", "watchtower"]
    legacy, guarded, savior, thief, dapp, tower = accounts = [Account(n) for n in names]
    safe = "0x" + "5afe" * 10
    tmp = tempfile.mkdtemp(prefix="limits-devnet-")
    node = None
    try:
        genesis = json.loads(sh(GETH, "--dev", "dumpgenesis").stdout)
        genesis["config"]["accountLimitsTime"] = 0
        for a in accounts:
            genesis["alloc"][a.addr[2:].lower()] = {"balance": hex(100 * ETH)}
        # The savior and the guardian of the protected account were registered over 14
        # days ago.
        slot = guarded.addr.lower() + "0" * 22
        genesis["alloc"][SYSTEM[2:].lower()] = {
            "balance": "0x0", "nonce": "0x1", "code": "0xfe",
            "storage": {slot + "02": "0x" + savior.addr[2:].lower().rjust(64, "0"),
                        slot + "04": "0x" + tower.addr[2:].lower().rjust(64, "0")}}
        json.dump(genesis, open(f"{tmp}/genesis.json", "w"))
        sh(GETH, "init", "--datadir", tmp, f"{tmp}/genesis.json")
        node = subprocess.Popen(
            [GETH, "--dev", "--dev.period", "1", "--datadir", tmp, "--http", "--http.port", str(PORT),
             "--ipcdisable", "--rpc.txfeecap", "0", "--verbosity", "3"], stdout=open(f"{tmp}/log", "w"), stderr=subprocess.STDOUT)
        for _ in range(100):
            if sh("cast", "chain-id", *RPC, check=False).returncode == 0:
                break
            time.sleep(0.2)
        else:
            raise SystemExit(open(f"{tmp}/log").read()[-3000:])

        policy, drainer = deploy(dapp, "Wallets.sol:PolicyWallet"), deploy(dapp, "Wallets.sol:Drainer")
        token = deploy(dapp, "LimitedToken.sol:LimitedToken")
        res = {}

        # Setup: both have a wallet policy of 1 ETH per day, 1000 tokens and an
        # unlimited approval to a dapp. One adds the protocol and token limits.
        for a in (legacy, guarded):
            delegate(a, policy, dapp)
            send(dapp, token, "mint(address,uint256)", a.addr, 1000 * ETH)
            send(a, token, "approve(address,uint256)", dapp.addr, MAX)
        send(guarded, SYSTEM, "setSpendingLimit(uint256,uint64)", ETH, 86400)
        send(guarded, token, "setSpendingLimit(uint128,uint64)", 10 * ETH, 86400)
        # A stop order, signed ahead of time and left with a watchtower. It must not be
        # the savior, who could then sweep at will.
        typed = json.dumps({
            "types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                       {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
                      "DeclareCompromised": [{"name": "account", "type": "address"}]},
            "primaryType": "DeclareCompromised",
            "domain": {"name": "AccountSecurity", "version": "1", "chainId": 1337, "verifyingContract": SYSTEM},
            "message": {"account": guarded.addr}})
        sig = sh("cast", "wallet", "sign", "--private-key", guarded.key, "--data", typed).stdout.strip()[2:]

        for name, a in (("wallet_policy_only", legacy), ("protocol_limit", guarded)):
            row = res[name] = {}
            start, took = balance(a.addr), balance(thief.addr)
            # The wallet policy does its job as long as the wallet is used.
            row["policy_blocks_5_eth_through_wallet"] = not send(
                a, a.addr, "send(address,uint256)", thief.addr, 5 * ETH, check=False, extra=["--gas-limit", 300000])[0]
            # Overpaying a colluding builder: a fee of up to 10 ETH, 4.2 ETH if used.
            r = send(a, thief.addr, check=False, extra=["--gas-limit", 50000, "--gas-price", 200000 * 10**9, "--priority-gas-price", 200000 * 10**9])
            row["fee_burn_response"] = "included" if r[0] else r[2][-160:]
            # The thief replaces the wallet, then takes what it can.
            delegate(a, drainer, thief)
            for milli in (99_000, 95_000, 50_000, 5_000, 900, 90):
                send(thief, a.addr, "drain(address,uint256)", thief.addr, milli * 10**15, check=False, extra=["--gas-limit", 300000])
            row["eth_lost"] = (start - balance(a.addr)) / ETH
            # The approved dapp turns malicious.
            before = int(call(token, "balanceOf(address)(uint256)", a.addr))
            for amount in (before, 10 * ETH, 9 * ETH):
                send(dapp, token, "transferFrom(address,address,uint256)", a.addr, thief.addr, amount, check=False, extra=["--gas-limit", 300000])
            row["tokens_lost"] = (before - int(call(token, "balanceOf(address)(uint256)", a.addr))) / ETH

        # Many pending fees which only fit the allowance one at a time must not
        # stall block production.
        nonce = int(sh("cast", "nonce", *RPC, guarded.addr).stdout)
        available = int(sh("cast", "call", *RPC, SYSTEM, "spendingLimitOf(address)(bool,uint256,uint64,uint256)", guarded.addr).stdout.split("\n")[3].split()[0])
        for i in range(4):
            price = available * 9 // 10 // 60000
            sh("cast", "send", *RPC, "--async", "--private-key", guarded.key, "--nonce", nonce + i, "--gas-limit", 60000,
               "--gas-price", price, "--priority-gas-price", price, thief.addr, check=False)
        time.sleep(3)
        mined = int(sh("cast", "nonce", *RPC, guarded.addr).stdout) - nonce
        head = int(sh("cast", "block-number", *RPC).stdout)
        send(thief, thief.addr)
        res["pool"] = {"submitted": 4, "mined": mined, "chain_alive": int(sh("cast", "block-number", *RPC).stdout) > head}

        # The watchtower relays the stop order, and the savior rescues what is left.
        send(tower, SYSTEM, "declareCompromisedBySig(address,uint8,bytes32,bytes32)", guarded.addr, int(sig[128:130], 16), "0x" + sig[:64], "0x" + sig[64:128])
        rec = res["recovery"] = {"compromised": call(SYSTEM, "isCompromised(address)(bool)", guarded.addr)}
        rec["thief_blocked"] = not send(thief, guarded.addr, "drain(address,uint256)", thief.addr, 1, check=False, extra=["--gas-limit", 300000])[0]
        rec["owner_transaction"] = send(guarded, safe, check=False, extra=["--gas-limit", 50000])[2][-120:]
        send(savior, SYSTEM, "saviorSweep(address,address,uint256)", guarded.addr, safe, MAX)
        left = int(call(token, "balanceOf(address)(uint256)", guarded.addr))
        send(savior, token, "saviorTransfer(address,address,uint256)", guarded.addr, safe, left)
        rec["eth_rescued"], rec["eth_left"] = balance(safe) / ETH, balance(guarded.addr) / ETH
        rec["tokens_rescued"] = int(call(token, "balanceOf(address)(uint256)", safe)) / ETH

        log = open(f"{tmp}/log").read()
        res["node_errors"] = [l for l in log.splitlines() if l.startswith(("ERROR", "CRIT", "panic", "Fatal"))][:5]
        json.dump(res, open(os.path.join(HERE, "results.json"), "w"), indent=2)
        print(json.dumps(res, indent=2))
    finally:
        if node:
            node.terminate()
            node.wait()
        shutil.rmtree(tmp)


main()
