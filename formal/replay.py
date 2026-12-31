"""Replays transactions recorded from geth in the model that was proven.
Every status and every storage slot has to match. Usage: replay.py traces.json"""
import collections, json, sys
from model import Concrete, Model

m = Model(Concrete(), sys.argv[2] if len(sys.argv) > 2 else None)


def decode(slots):
    h, p, sv, n, gu, ng = (int(x, 16) for x in slots)
    bits = lambda v, hi, w: (v >> (hi - w)) & ((1 << w) - 1)
    return {"lim": bool(h >> 248 & 1), "comp": bool(h >> 248 & 2), "pend": bool(h >> 248 & 4),
            "per": bits(h, 248, 32), "upd": bits(h, 216, 40), "lmt": bits(h, 176, 88), "spt": bits(h, 88, 88),
            "pHas": bits(p, 256, 8) != 0, "pPer": bits(p, 248, 32), "pEff": bits(p, 216, 40), "pLmt": bits(p, 176, 88),
            "sav": sv, "nP": bits(n, 256, 8) != 0, "nEff": bits(n, 224, 64), "nSav": bits(n, 160, 160),
            "gua": gu, "gP": bits(ng, 256, 8) != 0, "gEff": bits(ng, 224, 64), "nGua": bits(ng, 160, 160)}


stats = collections.Counter(); bad = 0
for i, tr in enumerate(json.load(open(sys.argv[1]))):
    s, me = decode(tr["slots"]), int(tr["self"], 16)
    for j, st in enumerate(tr["steps"]):
        op, now = st["op"], st["now"]
        a, b, caller, due, fee, refund = (int(st[k], 16) for k in ("a", "b", "caller", "due", "fee", "refund"))
        h = m.resolve(s, now); limited = fee > 0 and m.restricted(h)
        valid, ok = not (limited and fee > m.available(h)), False
        if valid:
            if fee: s, _ = m.debit(s, now, fee)
            if op == "transfer": s, ok = m.debit(s, now, a)
            elif op == "set_limit": s, ok = m.set_limit(s, now, True, a, b)
            elif op == "remove_limit": s, ok = m.set_limit(s, now, False, 0, 0)
            elif op == "set_savior": s, ok = m.set_savior(s, now, a, me)
            elif op == "set_guardian": s, ok = m.set_guardian(s, now, a, me)
            elif op == "lower_limit":
                if m.may_confirm(s, now, caller): s, ok = m.lower_limit(s, now, a, b)
            elif op == "confirm_limit":
                if m.may_confirm(s, now, caller): s, ok = m.confirm_limit(s, now, a, b, due)
            elif op == "declare_for":
                if m.may_declare(s, now, caller): s, ok = m.declare(s, now)
            elif op == "declare": s, ok = m.declare(s, now)
            else: ok = m.may_sweep(s, now, caller)
            if limited: s, _ = m.credit(s, now, refund)
        want = decode(st["slots"])
        if (valid, ok) != (st["valid"], st["ok"]) or s != want:
            bad += 1
            if bad <= 3: print(f"MISMATCH trace {i} step {j}: {st}\n  model {valid, ok} {s}\n  geth  {want}")
            s = want
        stats[op, "invalid" if not valid else "ok" if ok else "rejected"] += 1
for k, v in sorted(stats.items()): print(f"{k[0]:17} {k[1]:9} {v}")
print(f"{sum(stats.values())} transactions, {bad} mismatches"); sys.exit(bool(bad))
