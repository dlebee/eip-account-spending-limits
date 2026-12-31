"""Formal model of protocol-enforced account spending limits.

The transition functions below are written once and used twice:
  * prove.py runs them on symbolic terms, and Z3 proves properties of them;
  * replay.py runs them on integers, against traces recorded from geth.
They mirror core/accountsecurity/accountsecurity.go and core/vm/account_security.go.
Gas exhaustion and call frame reverts are not modelled: both leave the state as is.
"""
DELAY = 14 * 24 * 60 * 60
FIELDS = {  # name: sort
    "lim": "Bool", "comp": "Bool", "pend": "Bool", "per": "Int", "upd": "Int", "lmt": "Int", "spt": "Int",
    "pHas": "Bool", "pPer": "Int", "pEff": "Int", "pLmt": "Int",
    "sav": "Int", "nP": "Bool", "nEff": "Int", "nSav": "Int",
    "gua": "Int", "gP": "Bool", "gEff": "Int", "nGua": "Int",
}


class Concrete:
    """Evaluates on Python ints and bools."""
    def ite(self, c, a, b): return a if c else b
    def and_(self, *a): return all(a)
    def or_(self, *a): return any(a)
    def not_(self, a): return not a
    def eq(self, a, b): return a == b
    def le(self, a, b): return a <= b
    def lt(self, a, b): return a < b
    def add(self, *a): return sum(a)
    def sub(self, a, b): return a - b
    def mul(self, a, b): return a * b
    def floordiv(self, a, b, guard): return a // b if guard else 0


class Symbolic:
    """Builds SMT-LIB terms. A floor division becomes a fresh integer with the
    constraints that define it uniquely, which keeps queries polynomial."""
    def __init__(self):
        self.decls, self.defs, self.divs, self.n = [], [], [], 0

    def fresh(self, prefix, sort="Int"):
        self.n += 1
        name = f"{prefix}_{self.n}"
        self.decls.append((name, sort))
        return name

    def t(self, x):
        if x is True: return "true"
        if x is False: return "false"
        if isinstance(x, int): return str(x) if x >= 0 else f"(- {-x})"
        return x

    def op(self, name, *a): return f"({name} {' '.join(self.t(x) for x in a)})"
    def ite(self, c, a, b): return self.op("ite", c, a, b)
    def and_(self, *a): return self.op("and", True, *a)
    def or_(self, *a): return self.op("or", False, *a)
    def not_(self, a): return self.op("not", a)
    def eq(self, a, b): return self.op("=", a, b)
    def le(self, a, b): return self.op("<=", a, b)
    def lt(self, a, b): return self.op("<", a, b)
    def add(self, *a): return self.op("+", *a)
    def sub(self, a, b): return self.op("-", a, b)
    def mul(self, a, b): return self.op("*", a, b)
    def implies(self, a, b): return self.op("=>", a, b)

    def name(self, term, sort="Int"):
        v = self.fresh("v", sort)
        self.defs.append(self.eq(v, term))
        return v

    def floordiv(self, a, b, guard):
        q = self.fresh("q")
        self.defs.append(self.implies(guard, self.and_(
            self.le(0, q), self.le(self.mul(q, b), a), self.lt(a, self.add(self.mul(q, b), b)))))
        self.defs.append(self.implies(self.not_(guard), self.eq(q, 0)))
        self.divs.append(q)
        return q


class Model:
    """mutation names a deliberate defect, to check that the proofs notice it."""
    def __init__(self, backend, mutation=None):
        self.b, self.mut = backend, mutation

    def pick(self, c, x, y):
        return {k: (x[k] if x[k] is y[k] else self.b.ite(c, x[k], y[k])) for k in x}

    def stronger(self, l, p, ol, op):  # Limit.StrongerOrEqual
        b = self.b
        if self.mut == "ignore_rate": return b.le(l, ol)
        return b.and_(b.le(l, ol), b.le(b.mul(l, op), b.mul(ol, p)))

    def settle(self, s, now):  # Header.settle
        b = self.b
        g = b.and_(s["lim"], b.lt(s["upd"], now))
        r = b.floordiv(b.mul(s["lmt"], b.sub(now, s["upd"])), s["per"], g)
        if self.mut == "round_up": r = b.ite(g, b.add(r, 1), r)
        upd = s["upd"] if self.mut == "keep_updated" else b.ite(g, now, s["upd"])
        return dict(s, upd=upd,
                    spt=b.ite(g, b.ite(b.lt(r, s["spt"]), b.sub(s["spt"], r), 0), s["spt"]))

    def install(self, s, has, l, p, now):  # Header.SetLimit
        b = self.b
        spent = 0 if self.mut == "reset_spent" else b.ite(b.lt(l, s["spt"]), l, s["spt"])
        return dict(s, lim=has, lmt=b.ite(has, l, 0), per=b.ite(has, p, 0),
                    upd=b.ite(has, now, 0), spt=b.ite(has, spent, 0))

    def resolve(self, s, now):  # Resolve
        b = self.b
        h = self.settle(s, now)
        due = b.and_(h["pend"], b.not_(h["comp"]), b.le(h["pEff"], now))
        return self.pick(due, dict(self.install(h, h["pHas"], h["pLmt"], h["pPer"], now), pend=False), h)

    def saviors(self, s, now):  # securityCall.saviors: active, scheduled?
        b = self.b
        due = b.and_(s["nP"], b.le(s["nEff"], now))
        return b.ite(due, s["nSav"], s["sav"]), b.and_(s["nP"], b.not_(due))

    def store_saviors(self, s, active, present, sav, eff):
        b = self.b
        return dict(s, sav=active, nP=present, nSav=b.ite(present, sav, 0), nEff=b.ite(present, eff, 0))

    # The guardian has the same rules in slots of its own. These two let the code
    # for the savior run on them.
    def as_savior(self, s): return dict(s, sav=s["gua"], nP=s["gP"], nEff=s["gEff"], nSav=s["nGua"])

    def guardians(self, s, now): return self.saviors(self.as_savior(s), now)

    def restricted(self, h): return self.b.or_(h["lim"], h["comp"])

    def available(self, h):  # Header.Available
        b = self.b
        room = b.ite(b.lt(h["spt"], h["lmt"]), b.sub(h["lmt"], h["spt"]), 0)
        return room if self.mut == "compromised_spends" else b.ite(h["comp"], 0, room)

    # Every operation returns (state, ok). A rejected one leaves the state as is.
    def debit(self, s, now, x):  # Debit
        b = self.b
        h = self.resolve(s, now)
        free = b.or_(b.eq(x, 0), b.not_(self.restricted(h)))
        fits = b.le(x, self.available(h))
        new = dict(h, spt=b.add(h["spt"], x))
        return self.pick(b.and_(b.not_(free), fits), new, s), b.or_(free, fits)

    def credit(self, s, now, x):  # Credit
        b = self.b
        h = self.resolve(s, now)
        skip = b.or_(b.not_(h["lim"]), b.eq(h["spt"], 0), b.eq(x, 0))
        new = dict(h, spt=b.ite(b.lt(x, h["spt"]), b.sub(h["spt"], x), 0))
        return self.pick(skip, s, new), True

    def set_limit(self, s, now, has, l, p):  # setSpendingLimit, removeSpendingLimit
        b = self.b
        h = self.resolve(s, now)
        active, sched = self.saviors(s, now)
        saved = b.and_(b.not_(b.eq(active, 0)), b.not_(sched))
        settled = True if self.mut == "ignore_guardian_change" else b.not_(self.guardians(s, now)[1])
        if self.mut == "limit_without_savior": saved = True
        if self.mut == "ignore_savior_change": saved = b.not_(b.eq(active, 0))
        valid = b.or_(b.not_(has), b.and_(self.positive(l), b.lt(l, 2**88), b.lt(0, p), b.lt(p, 2**32)))
        ok = b.and_(valid, b.not_(h["comp"]), b.or_(h["lim"], b.and_(has, saved, settled)))
        at_once = b.or_(b.not_(h["lim"]), b.and_(has, self.stronger(l, p, h["lmt"], h["per"])))
        if self.mut == "weaken_at_once": at_once = True
        now_ = dict(self.install(h, has, l, p, now), pend=False)
        later = dict(h, pend=True, pHas=has, pLmt=b.ite(has, l, 0), pPer=b.ite(has, p, 0), pEff=b.add(now, DELAY))
        return self.pick(ok, self.pick(at_once, now_, later), s), ok

    def positive(self, l):  # a limit of zero can't be set
        return self.b.le(0, l) if self.mut == "zero_limit" else self.b.lt(0, l)

    def set_role(self, s, now, a, account, guardian):  # setRole
        b = self.b
        mine, other = (self.as_savior(s), s) if guardian else (s, self.as_savior(s))
        h = self.resolve(s, now)
        active, _ = self.saviors(mine, now)
        taken, coming = self.saviors(other, now)
        # A savior can be replaced, not removed. The zero address only cancels the first one.
        removable = b.or_(guardian, b.not_(b.eq(a, 0)), b.eq(active, 0))
        if self.mut == "savior_removed": removable = True
        # The account, its savior and its guardian are three addresses.
        distinct = b.or_(b.eq(a, 0), b.and_(b.not_(b.eq(a, taken)), b.not_(b.and_(coming, b.eq(a, other["nSav"])))))
        if self.mut == "same_roles": distinct = True
        alive = True if self.mut == "roles_after_compromise" else b.not_(h["comp"])
        ok = b.and_(b.not_(b.eq(a, account)), alive, removable, distinct)
        change = b.not_(b.eq(a, active))
        eff = b.add(now, DELAY)
        if self.mut == ("guardian_at_once" if guardian else "savior_at_once"): eff = now
        n = self.pick(ok, self.store_saviors(mine, active, change, a, eff), mine)
        if guardian: return dict(s, gua=n["sav"], gP=n["nP"], gEff=n["nEff"], nGua=n["nSav"]), ok
        return dict(s, sav=n["sav"], nP=n["nP"], nEff=n["nEff"], nSav=n["nSav"]), ok

    def set_savior(self, s, now, a, account): return self.set_role(s, now, a, account, False)  # setCompromisedSavior

    def set_guardian(self, s, now, a, account): return self.set_role(s, now, a, account, True)  # setGuardian

    def may_confirm(self, s, now, caller):  # the authorization of confirmSpendingLimit and of lowerSpendingLimit
        if self.mut == "confirm_by_anyone": return True
        active = self.guardians(s, now)[0]
        return self.b.and_(self.b.not_(self.b.eq(active, 0)), self.b.eq(active, caller))

    def lower_limit(self, s, now, l, p):  # lowerSpendingLimit
        b = self.b
        h = self.resolve(s, now)
        valid = b.and_(self.positive(l), b.lt(l, 2**88), b.lt(0, p), b.lt(p, 2**32))
        lower = True if self.mut == "guardian_raises" else self.stronger(l, p, h["lmt"], h["per"])
        alive = True if self.mut == "lower_compromised" else b.not_(h["comp"])
        ok = b.and_(valid, alive, h["lim"], lower)
        return self.pick(ok, dict(self.install(h, True, l, p, now), pend=self.mut == "lower_keeps_pending" and h["pend"]), s), ok

    def confirm_limit(self, s, now, l, p, due):  # confirmSpendingLimit, never for the removal
        b = self.b
        h = self.resolve(s, now)
        same = b.and_(b.eq(l, h["pLmt"]), b.eq(p, h["pPer"]), b.eq(due, h["pEff"]))
        if self.mut == "confirm_any_limit": same = True
        if self.mut == "confirm_any_time": same = b.and_(b.eq(l, h["pLmt"]), b.eq(p, h["pPer"]))
        higher = True if self.mut == "confirm_removal" else h["pHas"]
        ok = b.and_(b.not_(h["comp"]), h["pend"], higher, same)
        new = dict(self.install(h, h["pHas"], h["pLmt"], h["pPer"], now), pend=False)
        if self.mut == "confirm_leaks": new = dict(new, gEff=now)
        return self.pick(ok, new, s), ok

    def may_declare(self, s, now, caller):  # the authorization of declareCompromisedFor
        b = self.b
        if self.mut == "guardian_not_checked": return True
        gua, sav = self.guardians(s, now)[0], self.saviors(s, now)[0]
        by_guardian = b.and_(b.not_(b.eq(gua, 0)), b.eq(gua, caller))
        if self.mut == "savior_declares": return b.or_(by_guardian, b.and_(b.not_(b.eq(sav, 0)), b.eq(sav, caller)))
        return by_guardian

    def declare(self, s, now):  # declareCompromised, declareCompromisedFor
        b = self.b
        h = self.resolve(s, now)
        active, _ = self.saviors(s, now)
        ok = b.and_(b.not_(h["comp"]), b.not_(b.eq(active, 0)))
        if self.mut == "declare_without_savior": ok = b.not_(h["comp"])
        new = self.store_saviors(dict(h, comp=True, pend=False), active, False, 0, 0)
        if self.mut != "declare_keeps_guardian": new = dict(new, gua=self.guardians(s, now)[0], gP=False, gEff=0, nGua=0)
        if self.mut == "declare_keeps_next": new = dict(h, comp=True, pend=False)
        return self.pick(ok, new, s), ok

    def may_sweep(self, s, now, caller):  # the authorization of saviorSweep
        b = self.b
        return b.and_(self.resolve(s, now)["comp"], b.eq(self.saviors(s, now)[0], caller))
