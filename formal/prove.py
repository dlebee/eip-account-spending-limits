"""Proves the properties of model.py with Z3. Usage: prove.py [--mutants]

Each query asks Z3 for a counterexample; "unsat" means that there is none, for
all values and without a bound on the number of steps, as invariants are proven
by induction: they hold initially (init/*) and every operation keeps them.
"""
import os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from model import DELAY, FIELDS, Model, Symbolic

HERE = os.path.dirname(os.path.abspath(__file__))
MAXT, MAXADDR = 2**40, 2**160


class Query:
    def __init__(self, mut=None):
        self.b = Symbolic(); self.m = Model(self.b, mut); self.hyps = []; self.goals = []

    def var(self, n, sort="Int"): return self.b.fresh(n, sort)
    def assume(self, *h): self.hyps += h
    def show(self, *g): self.goals += g

    def state(self, tag="s"):
        s = {k: self.var(f"{tag}_{k}", sort) for k, sort in FIELDS.items()}
        return s

    def times(self, after=0):
        now = self.var("now"); self.assume(self.b.le(after, now), self.b.lt(self.b.add(now, DELAY), MAXT))
        return now

    def nat(self, n, bound=2**256):
        x = self.var(n); self.assume(self.b.le(0, x), self.b.lt(x, bound)); return x

    def flat(self, s):  # names the fields, which keeps nested terms small
        return {k: self.b.name(v, FIELDS[k]) for k, v in s.items()}

    def text(self, goal=True):
        b = self.b
        out = ["(set-option :smt.random_seed 1)"]
        out += [f"(declare-const {n} {s})" for n, s in b.decls]
        out += [f"(assert {b.t(x)})" for x in b.defs + self.hyps]
        if goal: out.append(f"(assert (not {b.and_(*self.goals)}))")
        return "\n".join(out + ["(check-sat)"]) + "\n"


def wf(q, s, now):
    """Well-formed storage: fields fit their widths and flags agree."""
    b = q.b; rng = lambda x, n: b.and_(b.le(0, x), b.lt(x, n))
    return b.and_(
        rng(s["per"], 2**32), rng(s["lmt"], 2**88), rng(s["spt"], 2**88), b.le(0, s["upd"]), b.le(s["upd"], now),
        b.le(s["spt"], s["lmt"]), rng(s["pPer"], 2**32), rng(s["pLmt"], 2**88), rng(s["pEff"], MAXT),
        rng(s["sav"], MAXADDR), rng(s["nSav"], MAXADDR), rng(s["nEff"], MAXT),
        rng(s["gua"], MAXADDR), rng(s["nGua"], MAXADDR), rng(s["gEff"], MAXT),
        b.implies(s["lim"], b.and_(b.lt(0, s["per"]), b.lt(0, s["lmt"]))), b.implies(b.not_(s["lim"]), b.eq(s["lmt"], 0)),
        b.implies(s["pend"], b.and_(s["lim"], b.not_(s["comp"]))),
        b.implies(b.and_(s["pend"], s["pHas"]), b.and_(b.lt(0, s["pPer"]), b.lt(0, s["pLmt"]))),
        b.implies(b.and_(s["nP"], b.eq(s["nSav"], 0)), b.eq(s["sav"], 0)),
        b.implies(s["comp"], b.and_(b.not_(s["nP"]), b.not_(s["gP"]), b.not_(b.eq(s["sav"], 0)))))


def differ(q, s, t):
    """The savior and the guardian differ at the time t, also from what is scheduled for the other."""
    b, m = q.b, q.m
    (sa, ss), (ga, gs) = m.saviors(s, t), m.guardians(s, t)
    ne = lambda x, y, c=True: b.implies(b.and_(c, b.not_(b.eq(x, 0))), b.not_(b.eq(x, y)))
    return b.and_(ne(sa, ga), ne(sa, s["nGua"], gs), ne(s["nSav"], ga, ss), ne(s["nSav"], s["nGua"], b.and_(ss, gs)))


def saved(q, s, now, t):
    """Unless the limit is gone by now, a savior is active at the later time t."""
    b = q.b
    gone = b.and_(s["pend"], b.not_(s["pHas"]), b.le(s["pEff"], now))
    return b.implies(b.and_(s["lim"], b.not_(gone)), b.not_(b.eq(q.m.saviors(s, t)[0], 0)))


OPS = ["debit", "credit", "set_limit", "remove_limit", "set_savior", "set_guardian", "declare", "lower_limit"]
CONFIRM = ["confirm_limit"]  # by the guardian, so not by a thief


def apply(q, op, s, now):
    """Runs op with arbitrary arguments. Returns state, ok and net outflow."""
    b, m = q.b, q.m
    if op == "debit":
        x = q.nat("x"); n, ok = m.debit(s, now, x); return n, ok, b.ite(ok, x, 0)
    if op == "credit":
        x = q.nat("x"); n, ok = m.credit(s, now, x); return n, ok, b.sub(0, x)
    if op == "set_limit":
        n, ok = m.set_limit(s, now, True, q.nat("l"), q.nat("p")); return n, ok, 0
    if op == "remove_limit":
        n, ok = m.set_limit(s, now, False, 0, 0); return n, ok, 0
    if op == "set_savior":
        n, ok = m.set_savior(s, now, q.nat("a", MAXADDR), q.nat("self", MAXADDR)); return n, ok, 0
    if op == "set_guardian":
        n, ok = m.set_guardian(s, now, q.nat("a", MAXADDR), q.nat("self", MAXADDR)); return n, ok, 0
    if op == "lower_limit":
        n, ok = m.lower_limit(s, now, q.nat("l"), q.nat("p")); return n, ok, 0
    if op == "confirm_limit":
        n, ok = m.confirm_limit(s, now, q.nat("l"), q.nat("p"), q.nat("due")); return n, ok, 0
    n, ok = m.declare(s, now); return n, ok, 0


def lemmas():
    """Facts on products, over the reals and hence also over the integers."""
    def real(vs, hyps, goal):
        return "\n".join([f"(declare-const {v} Real)" for v in vs.split()] + [f"(assert {h})" for h in hyps] +
                         [f"(assert (not {goal}))", "(check-sat)"]) + "\n"
    yield "lemma/monotone", real("a b c", ["(<= a b)", "(<= 0 c)"], "(<= (* a c) (* b c))"), "a<=b and c>=0 imply a*c<=b*c"
    yield "lemma/rate", real("r p l d l0 p0 u v", ["(> p 0)", "(>= d 0)", "(>= p0 0)", "(= u (* l d))", "(<= (* r p) u)", "(<= (* l p0) (* l0 p))",
        "(<= (* (* r p) p0) (* u p0))", "(<= (* (* l p0) d) (* (* l0 p) d))", "(= v (- (* r p0) (* l0 d)))"], "(<= v 0)"), \
        "a stronger limit restores no more than the original one in the same time"


def mono(q, a, b_, c):  # instance of lemma/monotone
    b = q.b; q.assume(b.implies(b.and_(b.le(a, b_), b.le(0, c)), b.le(b.mul(a, c), b.mul(b_, c))))


def rate(q, r, p, l, d, l0, p0):  # instance of lemma/rate
    b = q.b; q.assume(b.implies(b.and_(b.lt(0, p), b.le(0, d), b.le(0, p0), b.le(b.mul(r, p), b.mul(l, d)), b.le(b.mul(l, p0), b.mul(l0, p))),
                               b.le(b.mul(r, p0), b.mul(l0, d))))


def queries(mut=None):
    Q = lambda: Query(mut)

    # -- encoding, on bit vectors ------------------------------------------
    def bv(decls, goal):
        return "\n".join([f"(declare-const {n} (_ BitVec {w}))" for n, w in decls] + [f"(assert (not {goal}))", "(check-sat)"]) + "\n"
    def roundtrip(fs):
        c = "(concat " + " ".join(n for n, _ in fs) + ")"; hi = 256; parts = []
        for n, w in fs: parts.append(f"(= {n} ((_ extract {hi-1} {hi-w}) {c}))"); hi -= w
        assert hi == 0
        return bv(fs, "(and " + " ".join(parts) + ")")
    yield "encoding/header", roundtrip([("flags", 8), ("period", 32), ("updated", 40), ("limit", 88), ("spent", 88)]), "the header slot decodes to what was encoded"
    yield "encoding/pending", roundtrip([("has", 8), ("period", 32), ("eff", 40), ("limit", 88), ("zero", 88)]), "same for the pending limit slot"
    yield "encoding/savior", roundtrip([("present", 8), ("zero", 24), ("eff", 64), ("savior", 160)]), "same for the pending savior and guardian slots"
    yield "encoding/slots", bv([("a", 160), ("c", 160), ("f", 8), ("g", 8)],
        "(=> (= (concat a (_ bv0 88) f) (concat c (_ bv0 88) g)) (and (= a c) (= f g)))"), "no two accounts or fields share a slot"
    yield "encoding/overflow", bv([("l", 88), ("d", 64), ("p", 32), ("m", 88)],
        "(and (bvumul_noovfl ((_ zero_extend 168) l) ((_ zero_extend 192) d)) (bvumul_noovfl ((_ zero_extend 168) l) ((_ zero_extend 224) p)) "
        "(bvuge (bvadd ((_ zero_extend 168) l) ((_ zero_extend 168) m)) ((_ zero_extend 168) l)))"), "256-bit arithmetic of the accounting never wraps"

    # -- comparison of limits ----------------------------------------------
    q = Q(); b, m = q.b, q.m; l = [q.nat(f"l{i}", 2**88) for i in range(3)]; p = [q.nat(f"p{i}", 2**32) for i in range(3)]
    q.assume(*[b.lt(0, x) for x in p]); q.show(m.stronger(l[0], p[0], l[0], p[0])); yield "order/reflexive", q, "a limit is as strong as itself"
    q = Q(); b, m = q.b, q.m; r, p, l, d, l0, p0 = (q.nat(n) for n in "r p l d l0 p0".split())
    q.assume(b.lt(0, p), m.stronger(l, p, l0, p0), b.le(b.mul(r, p), b.mul(l, d))); rate(q, r, p, l, d, l0, p0)
    q.show(b.le(l, l0), b.le(b.mul(r, p0), b.mul(l0, d))); yield "order/meaning", q, "a tightening allows neither a larger burst nor a higher rate"

    # -- token bucket ------------------------------------------------------
    q = Q(); b, m = q.b, q.m; s = q.state(); t1 = q.times(); t2 = q.times(t1)
    q.assume(wf(q, s, t1), s["lim"]); s = dict(s, comp=False)
    q.assume(b.le(s["upd"], t1)); h1, h2 = m.settle(s, t1), m.settle(s, t2)
    r1, r2 = b.divs[0], b.divs[1]
    mono(q, b.add(r2, 1), r1, s["per"]); mono(q, b.sub(t1, s["upd"]), b.sub(t2, s["upd"]), s["lmt"])
    q.show(b.le(m.available(h1), m.available(h2)), b.le(m.available(h2), s["lmt"])); yield "bucket/monotone", q, "waiting never lowers the allowance, and it never exceeds the limit"
    q = Q(); b, m = q.b, q.m; s = q.state(); t1 = q.times(); t2 = q.times(t1)
    q.assume(wf(q, s, t1), s["lim"], b.lt(s["upd"], t1), b.lt(t1, t2)); a = q.flat(m.settle(s, t1)); twice, once = m.settle(a, t2), m.settle(s, t2)
    ra, rb, rc = b.divs; d1, d2 = b.sub(t1, s["upd"]), b.sub(t2, t1)
    q.assume(b.eq(b.mul(s["lmt"], b.sub(t2, s["upd"])), b.add(b.mul(s["lmt"], d1), b.mul(s["lmt"], d2))))
    mono(q, b.add(rc, 1), b.add(ra, rb), s["per"]); mono(q, b.add(ra, rb, 2), rc, s["per"])
    q.show(b.le(once["spt"], twice["spt"]), b.le(twice["spt"], b.add(once["spt"], 1))); yield "bucket/split", q, "extra updates never help a thief, and cost the owner at most 1 wei each"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times()
    q.assume(wf(q, s, now), s["lim"], b.le(b.add(s["upd"], s["per"]), now)); h = m.settle(s, now)
    mono(q, s["per"], b.sub(now, s["upd"]), s["lmt"]); mono(q, b.add(b.divs[0], 1), s["lmt"], s["per"])
    q.show(b.eq(h["spt"], 0)); yield "bucket/refill", q, "after one quiet period the whole allowance is back"

    # -- invariants of all reachable states ----------------------------------
    q = Q(); s = {k: (False if so == "Bool" else 0) for k, so in FIELDS.items()}; now = q.times(); t = q.times(now)
    q.show(wf(q, s, now), saved(q, s, now, t)); yield "init/storage", q, "empty storage satisfies the invariants"
    q = Q(); s = q.state(); now = q.times(); later = q.times(now); t = q.times(later); q.assume(wf(q, s, now), saved(q, s, now, t))
    q.show(wf(q, s, later), saved(q, s, later, t)); yield "init/time_passes", q, "and so does the mere passing of time"
    for op in OPS + CONFIRM:
        q = Q(); s = q.state(); now = q.times(); t = q.times(now)
        q.assume(wf(q, s, now), saved(q, s, now, now), saved(q, s, now, t)); n, _, _ = apply(q, op, s, now)
        q.show(wf(q, q.flat(n), now)); yield f"wellformed/{op}", q, f"{op} keeps the storage well-formed"
        q = Q(); s = q.state(); now = q.times(); t = q.times(now)
        q.assume(wf(q, s, now), saved(q, s, now, now), saved(q, s, now, t))
        n, _, _ = apply(q, op, s, now)
        q.show(saved(q, q.flat(n), now, t)); yield f"has_savior/{op}", q, f"{op} never leaves a limited account without a savior, at any later time"
    # -- three roles ---------------------------------------------------------------
    q = Q(); s = {k: (False if so == "Bool" else 0) for k, so in FIELDS.items()}; now = q.times(); q.show(differ(q, s, now)); yield "roles/init", q, "empty storage has no address in two roles"
    q = Q(); s = q.state(); now = q.times(); t = q.times(now); q.assume(wf(q, s, now), differ(q, s, now)); q.show(differ(q, s, t)); yield "roles/time_passes", q, "nor does the passing of time put one in two roles"
    for op in OPS + CONFIRM:
        q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); t = q.times(now); q.assume(wf(q, s, now), differ(q, s, now)); n, _, _ = apply(q, op, s, now); n = q.flat(n)
        q.show(differ(q, n, now), differ(q, n, t)); yield f"roles/{op}", q, f"{op} never makes one address both savior and guardian"
        q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); t = q.times(now); q.assume(wf(q, s, now), b.not_(b.eq(m.saviors(s, now)[0], 0))); n, _, _ = apply(q, op, s, now); n = q.flat(n)
        q.show(b.not_(b.eq(m.saviors(n, t)[0], 0))); yield f"savior_stays/{op}", q, f"after {op}, an account that had a savior still has one, at any later time"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); me = q.nat("self", MAXADDR); a = q.nat("a", MAXADDR); q.assume(wf(q, s, now))
    r = [m.set_savior(s, now, a, me), m.set_guardian(s, now, a, me)]; q.assume(b.or_(r[0][1], r[1][1])); q.show(b.not_(b.eq(a, me))); yield "roles/not_the_account", q, "an account can't be its own savior or guardian"

    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); q.assume(wf(q, s, now), saved(q, s, now, now), m.resolve(s, now)["lim"], b.not_(s["comp"]))
    q.show(m.declare(s, now)[1]); yield "killswitch/available", q, "the kill switch of a limited account always works"

    # -- main theorem: what a thief can take within 14 days --------------------
    def bound(q, s, t0, l0, p0, hz, out):
        b = q.b; ahead = b.le(b.mul(b.add(b.sub(s["lmt"], s["spt"]), out), p0), b.add(b.mul(l0, p0), b.mul(l0, b.sub(s["upd"], t0))))
        return b.and_(s["lim"], q.m.stronger(s["lmt"], s["per"], l0, p0), b.implies(s["pend"], b.le(hz, s["pEff"])),
                      b.or_(b.and_(b.lt(s["upd"], t0), b.le(out, 0)), b.and_(b.le(t0, s["upd"]), ahead)))
    def setup(q):
        b = q.b; s = q.state(); t0 = q.times(); now = q.times(t0); l0 = q.nat("L0", 2**88); p0 = q.nat("P0", 2**32); hz = q.nat("H", MAXT)
        q.assume(wf(q, s, now), b.lt(0, p0), b.le(hz, b.add(t0, DELAY)), b.lt(now, hz)); return s, t0, now, l0, p0, hz
    q = Q(); b = q.b; s, t0, now, l0, p0, hz = setup(q)
    q.assume(b.eq(now, t0), s["lim"], b.eq(s["lmt"], l0), b.eq(s["per"], p0), b.implies(s["pend"], b.le(hz, s["pEff"])))
    mono(q, b.sub(s["lmt"], s["spt"]), l0, p0)
    q.show(bound(q, s, t0, l0, p0, hz, 0)); yield "init/thief", q, "the bound holds when the thief starts"
    for op in OPS:
        q = Q(); b = q.b; s, t0, now, l0, p0, hz = setup(q); out = q.var("N")
        q.assume(bound(q, s, t0, l0, p0, hz, out)); n, _, flow = apply(q, op, s, now); n = q.flat(n); out2 = b.name(b.add(out, flow))
        r = b.divs[0]; sum2 = b.name(b.add(b.sub(n["lmt"], n["spt"]), out2)); sum1 = b.name(b.add(b.sub(s["lmt"], s["spt"]), out, r))
        dt = b.sub(now, s["upd"]); rate(q, r, s["per"], s["lmt"], dt, l0, p0); mono(q, sum2, sum1, p0); mono(q, sum2, l0, p0)
        # distributive laws, spelled out for the solver
        q.assume(b.eq(b.mul(sum1, p0), b.add(b.mul(b.add(b.sub(s["lmt"], s["spt"]), out), p0), b.mul(r, p0))),
                 b.eq(b.mul(sum2, p0), b.mul(b.add(b.sub(n["lmt"], n["spt"]), out2), p0)),
                 b.eq(b.mul(l0, b.sub(now, t0)), b.add(b.mul(l0, b.sub(s["upd"], t0)), b.mul(l0, dt))), b.le(0, b.mul(l0, b.sub(now, t0))))
        q.show(bound(q, n, t0, l0, p0, hz, out2)); yield f"thief/{op}", q, f"{op} by a thief keeps the bound"
    q = Q(); b = q.b; s, t0, now, l0, p0, hz = setup(q); out = q.var("N"); q.assume(bound(q, s, t0, l0, p0, hz, out))
    mono(q, out, b.add(b.sub(s["lmt"], s["spt"]), out), p0); mono(q, b.sub(s["upd"], t0), b.sub(now, t0), l0); mono(q, out, 0, p0)
    q.assume(b.le(0, b.mul(l0, p0)), b.le(0, b.mul(l0, b.sub(now, t0))))
    q.show(b.le(b.mul(out, p0), b.add(b.mul(l0, p0), b.mul(l0, b.sub(now, t0))))); yield "thief/conclusion", q, "hence stolen <= limit + limit * t / period"

    # -- savior ----------------------------------------------------------------
    for op in OPS:
        q = Q(); b, m = q.b, q.m; s = q.state(); t0 = q.times(); now = q.times(t0); t = q.times(now); s0 = q.nat("S0", MAXADDR); hz = b.add(t0, DELAY)
        inv = lambda s: b.and_(b.implies(b.not_(s["nP"]), b.eq(s["sav"], s0)), b.implies(s["nP"], b.or_(b.and_(b.eq(s["sav"], s0), b.le(hz, s["nEff"])))))
        q.assume(wf(q, s, now), b.lt(now, hz), inv(s)); n, _, _ = apply(q, op, s, now); n = q.flat(n)
        q.assume(b.lt(t, hz)); q.show(inv(n), b.eq(m.saviors(n, t)[0], s0)); yield f"savior_kept/{op}", q, f"{op} by a thief can't replace the savior within 14 days"

    # -- guardian --------------------------------------------------------------
    for op in OPS:
        q = Q(); b, m = q.b, q.m; s = q.state(); t0 = q.times(); now = q.times(t0); t = q.times(now); g0 = q.nat("G0", MAXADDR); hz = b.add(t0, DELAY)
        inv = lambda s: b.and_(b.eq(s["gua"], g0), b.implies(s["gP"], b.le(hz, s["gEff"])))
        q.assume(wf(q, s, now), b.lt(now, hz), inv(s)); n, _, _ = apply(q, op, s, now); n = q.flat(n)
        q.assume(b.lt(t, hz)); q.show(inv(n), b.eq(m.guardians(n, t)[0], g0)); yield f"guardian_kept/{op}", q, f"{op} by a thief can't replace the guardian within 14 days"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR)
    q.assume(wf(q, s, now), saved(q, s, now, now), m.resolve(s, now)["lim"], b.not_(s["comp"]), b.not_(b.eq(c, 0)), b.eq(m.guardians(s, now)[0], c))
    q.show(m.may_declare(s, now, c), m.declare(s, now)[1]); yield "guardian/can_declare", q, "the guardian can declare a limited account compromised, whatever happened to its key"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR); g = m.guardians(s, now)[0]
    q.assume(wf(q, s, now), m.may_declare(s, now, c)); q.show(b.not_(b.eq(c, 0)), b.eq(c, g)); yield "declare_for/only", q, "nobody but the guardian can declare for an account"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR)
    q.assume(wf(q, s, now), differ(q, s, now), b.not_(b.eq(c, 0)), b.eq(m.saviors(s, now)[0], c)); q.show(b.not_(m.may_declare(s, now, c))); yield "savior/never_declares", q, "the savior, who would get the funds, can never declare an account compromised"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR)
    q.assume(wf(q, s, now), differ(q, s, now), b.not_(s["comp"]), m.may_declare(s, now, c)); n, ok = m.declare(s, now); n = q.flat(n); t = q.times(now)
    q.show(b.implies(ok, b.not_(m.may_sweep(n, t, c)))); yield "guardian/never_sweeps", q, "whoever declares for an account can't take its funds afterwards"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); me = q.nat("self", MAXADDR); act = m.guardians(s, now)[0]
    q.assume(wf(q, s, now), differ(q, s, now), saved(q, s, now, now), b.not_(s["comp"]), m.resolve(s, now)["lim"], b.not_(b.eq(act, me))); n, ok = m.set_guardian(s, now, act, me)
    q.show(ok, b.not_(n["gP"]), b.eq(n["gua"], act)); yield "owner/cancel_guardian", q, "the owner can cancel a scheduled guardian change"

    q = Q(); b, m = q.b, q.m; s = q.state(); t0 = q.times(); h = m.resolve(s, t0); q.assume(wf(q, s, t0), b.not_(h["lim"])); sav, gua = m.saviors(s, t0)[0], m.guardians(s, t0)[0]
    n, ok = m.set_limit(s, t0, True, q.nat("l"), q.nat("p")); n = q.flat(n); q.assume(ok); t = q.times(t0)
    q.show(b.eq(m.saviors(n, t)[0], sav), b.eq(m.guardians(n, t)[0], gua)); yield "owner/first_limit", q, "when a first limit is set, no change of the savior or guardian is on its way"

    # -- confirmations -----------------------------------------------------------
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR); g = m.guardians(s, now)[0]
    q.assume(wf(q, s, now), b.or_(b.eq(g, 0), b.not_(b.eq(g, c)))); q.show(b.not_(m.may_confirm(s, now, c))); yield "confirm/only", q, "only the guardian can confirm or lower a limit, and nobody at all without one"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); l, p = q.nat("l"), q.nat("p"); q.assume(wf(q, s, now)); h = m.resolve(s, now); n, ok = m.lower_limit(s, now, l, p); q.assume(ok)
    q.show(n["lim"], b.eq(n["lmt"], l), b.eq(n["per"], p), b.le(l, h["lmt"]), b.le(b.mul(l, h["per"]), b.mul(h["lmt"], p)), b.or_(b.eq(n["spt"], h["spt"]), b.eq(n["spt"], l)), b.not_(n["pend"]), *[b.eq(n[k], s[k]) for k in ("comp", "sav", "nP", "nEff", "nSav", "gua", "gP", "gEff", "nGua")]); yield "guardian/only_lowers", q, "on its own, a guardian can only make the limit stricter, and never changes a savior or guardian"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); q.assume(wf(q, s, now), b.not_(m.resolve(s, now)["pend"]))
    r = [apply(q, op, s, now) for op in CONFIRM]; q.show(*[b.not_(ok) for _, ok, _ in r], *[b.eq(n[k], s[k]) for n, _, _ in r for k in FIELDS]); yield "confirm/alone", q, "a guardian has nothing to confirm unless the account has scheduled it"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); l, p, due = q.nat("l"), q.nat("p"), q.nat("due"); q.assume(wf(q, s, now)); n, ok = m.confirm_limit(s, now, l, p, due); q.assume(ok)
    q.show(b.eq(n["lmt"], l), b.eq(n["per"], p), n["lim"], b.lt(0, l), s["pHas"], b.not_(n["pend"]), s["pend"], b.eq(due, s["pEff"]), b.lt(now, due),
           *[b.eq(n[k], s[k]) for k in FIELDS if k not in ("lmt", "per", "lim", "pend", "upd", "spt")]); yield "confirm/exact_limit", q, "a confirmation applies the limit it names, of the scheduling it names, never removes the limit, and changes nothing else"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); l, p = q.nat("l"), q.nat("p"); q.assume(wf(q, s, now), s["pend"], b.lt(now, s["pEff"]), b.not_(s["comp"]))
    n, ok = m.confirm_limit(s, now, l, p, q.nat("due")); q.assume(ok); h = m.resolve(s, now); q.show(b.implies(s["pHas"], b.or_(b.eq(n["spt"], h["spt"]), b.eq(n["spt"], n["lmt"])))); yield "confirm/keeps_spent", q, "a confirmed limit still counts what was already spent"

    # -- compromised accounts ----------------------------------------------------
    for op in OPS + CONFIRM:
        q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); t = q.times(now); q.assume(wf(q, s, now), s["comp"])
        n, _, flow = apply(q, op, s, now); n = q.flat(n)
        q.show(n["comp"], b.le(flow, 0), b.eq(m.saviors(n, t)[0], s["sav"]), b.eq(m.saviors(s, now)[0], s["sav"]))
        yield f"compromised/{op}", q, f"after the kill switch, {op} moves no ETH, never lifts it and keeps the savior"
        if op not in ("debit", "credit"):
            q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); q.assume(wf(q, s, now), s["comp"]); n, ok, _ = apply(q, op, s, now)
            q.show(b.not_(ok), *[b.eq(n[k], s[k]) for k in FIELDS]); yield f"frozen/{op}", q, f"after the kill switch, {op} is refused and changes nothing"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); t = q.times(now); q.assume(wf(q, s, now)); n, ok = m.declare(s, now); n = q.flat(n); c = q.nat("caller", MAXADDR)
    q.assume(ok); q.show(n["comp"], b.eq(q.m.may_sweep(n, t, c), b.eq(c, m.saviors(s, now)[0]))); yield "killswitch/sweep", q, "afterwards exactly the active savior can sweep"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); c = q.nat("caller", MAXADDR); q.assume(wf(q, s, now), b.not_(s["comp"]))
    q.show(b.not_(m.may_sweep(s, now, c))); yield "killswitch/no_early_sweep", q, "before it nobody can sweep"

    # -- owner ---------------------------------------------------------------------
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); h = m.resolve(s, now)
    q.assume(wf(q, s, now), h["lim"], b.not_(s["comp"])); n, ok = m.set_limit(s, now, True, h["lmt"], h["per"])
    q.show(ok, b.not_(n["pend"]), b.eq(n["lmt"], h["lmt"]), b.eq(n["per"], h["per"]), b.eq(n["spt"], h["spt"])); yield "owner/cancel_limit", q, "the owner can cancel a scheduled weakening"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); me = q.nat("self", MAXADDR); act = m.saviors(s, now)[0]
    q.assume(wf(q, s, now), differ(q, s, now), saved(q, s, now, now), b.not_(s["comp"]), m.resolve(s, now)["lim"], b.not_(b.eq(act, me))); n, ok = m.set_savior(s, now, act, me)
    q.show(ok, b.not_(n["nP"]), b.eq(n["sav"], act)); yield "owner/cancel_savior", q, "the owner can cancel a scheduled savior change"
    for op in ("debit", "credit"):
        q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); q.assume(wf(q, s, now), b.not_(s["lim"]), b.not_(s["comp"])); n, ok, _ = apply(q, op, s, now)
        q.show(ok, *[b.eq(n[k], s[k]) for k in FIELDS]); yield f"not_opted_in/{op}", q, f"{op} never fails nor writes for accounts that did not opt in"

    # -- fees --------------------------------------------------------------------------
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); gl, used = q.nat("gas", 2**64), q.nat("used", 2**64); price, cap = q.nat("price"), q.nat("cap"); bg, bp, bc = q.nat("blobgas", 2**64), q.nat("blobprice"), q.nat("blobcap")
    q.assume(wf(q, s, now), b.le(price, cap), b.le(bp, bc), b.le(used, gl)); mono(q, price, cap, gl); mono(q, bp, bc, bg); mono(q, used, gl, price); h = m.resolve(s, now)
    worst = b.add(b.mul(cap, gl), b.mul(bc, bg)); paid = b.name(b.add(b.mul(price, gl), b.mul(bp, bg))); q.assume(m.restricted(h), b.le(worst, m.available(h)), b.le(0, paid))
    _, ok = m.debit(s, now, paid); q.show(ok); yield "fees/covered", q, "a valid transaction's prepaid fee is always recorded"
    q = Q(); b, m = q.b, q.m; s = q.state(); now = q.times(); paid, back = q.nat("paid"), q.nat("back"); q.assume(wf(q, s, now), b.le(back, paid)); h = q.flat(m.resolve(s, now))
    q.assume(wf(q, h, now), h["lim"], b.not_(h["pend"]), b.eq(h["upd"], now), b.lt(0, paid)); n, ok = m.debit(h, now, paid); n = q.flat(n); e, _ = m.credit(n, now, back)
    q.assume(ok); q.show(b.eq(e["spt"], b.add(h["spt"], b.sub(paid, back)))); yield "fees/exact", q, "after the refund exactly the fee paid counts against the limit"


def z3(text, name, timeout):
    path = os.path.join(HERE, "smt", name.replace("/", "_") + ".smt2")
    if "@" in name: os.makedirs(os.path.join(HERE, "smt", "mutants"), exist_ok=True); path = os.path.join(HERE, "smt", "mutants", name.replace("/", "_") + ".smt2")
    open(path, "w").write(text); t = time.time()
    out = subprocess.run(["z3", f"-T:{timeout}", path], capture_output=True, text=True).stdout.strip().split("\n")[0]
    return out, time.time() - t


def main():
    os.makedirs(os.path.join(HERE, "smt"), exist_ok=True); pool = ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 2)); bad = 0
    if "--mutants" not in sys.argv:
        jobs = [(n, q, d, pool.submit(z3, q if isinstance(q, str) else q.text(), n, 60)) for n, q, d in [*lemmas(), *queries()]]
        # The assumptions must be satisfiable, or a proof would say nothing.
        sane = {n: pool.submit(z3, q.text(goal=False), n + "/assumptions", 60) for n, q, _, _ in jobs if not isinstance(q, str)}
        for n, _, d, f in jobs:
            r, t = f.result(); v = sane[n].result()[0] if n in sane else "-"; good = r == "unsat" and v in ("sat", "-"); bad += not good
            print(f"{'PROVED' if good else 'FAILED'}  {n:28} {t:5.1f}s  {d}" + ("" if good else f"   [{r}, assumptions {v}]"))
        print(f"\n{len(jobs) - bad} of {len(jobs)} proved, assumptions of {len(sane)} checked to be satisfiable")
    else:
        muts = "ignore_rate round_up keep_updated reset_spent compromised_spends limit_without_savior ignore_savior_change weaken_at_once savior_at_once declare_without_savior declare_keeps_next ignore_guardian_change guardian_at_once guardian_not_checked savior_declares guardian_raises confirm_by_anyone confirm_any_limit confirm_any_time confirm_leaks confirm_removal zero_limit same_roles savior_removed declare_keeps_guardian roles_after_compromise lower_compromised lower_keeps_pending".split()
        jobs = [(mu, [(n, pool.submit(z3, q.text(), f"{mu}@{n}", 10)) for n, q, _ in queries(mu) if not isinstance(q, str)]) for mu in muts]
        for mu, fs in jobs:
            hit = [n for n, f in fs if f.result()[0] == "sat"]; bad += not hit
            print(f"{'CAUGHT' if hit else 'MISSED'}  {mu:24} counterexample in {', '.join(hit) or 'nothing'}")
    sys.exit(bool(bad))


main()
