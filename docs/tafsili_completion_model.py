"""Executable specification of design v2.1 section 4.2 (the completion algorithm), pure Python, no Frappe.

Changes against the first draft, from the review: candidates are filtered by what the layer allows before
one is picked (no dead ends); a source is strong (a field of the row) or weak (looked up from the account)
and only strong sources contradict a typed value; what to do when the row's master has no Tafsili account is
a per-layer setting (refuse / use the default leaf / leave empty); the only-possible-leaf fill exists only for
layers whose groups are all manual and is a layer option; the server fills empty cells only; an active
cost-center allocation defers the cost-center layer from step A to step C. From the technical review: a value
filled by completion carries an automatic marker and is recomputed (never compared) when the row is saved
again, copied, amended or split; at step C a value in a layer the row's own account lacks is dropped (a copy
made by ERPNext), at step A it is refused (a user error); a stored value is carried to a GL row only where that
row's account has the layer and accepts the leaf.

Run: python complete_model.py   -> prints every case and exits non-zero on an unexpected outcome.
"""
from dataclasses import dataclass, field

CHECK, FILL, OFF = "check", "fill", "off"
ALL, ONLY, EXCEPT = "all", "only", "except"
PARTY_DOCTYPES = ("Customer", "Supplier", "Employee", "Shareholder")
STRONG, WEAK = "strong", "weak"


@dataclass
class Leaf:
    name: str
    group: str
    company: str = "C1"
    disabled: bool = False
    refs: set = field(default_factory=set)  # {(doctype, master name)}


@dataclass
class Group:
    name: str
    company: str = "C1"
    disabled: bool = False
    masters: dict = field(default_factory=dict)  # doctype -> behavior; empty = a manual group


@dataclass
class Layer:
    number: int
    mandatory: bool
    targets: list  # [(group, scope, listed leaves)] in the account's target order
    default_leaf: str | None = None
    if_no_leaf: str | None = None  # refuse | default | empty ; None = refuse if mandatory else empty
    auto_single: bool = True  # fill the only possible leaf (manual groups only)

    def policy(self):
        return self.if_no_leaf or ("refuse" if self.mandatory else "empty")


class World:
    def __init__(self, groups, leaves, bank_by_account=None):
        self.groups = {g.name: g for g in groups}
        self.leaves = {leaf.name: leaf for leaf in leaves}
        self.bank_by_account = bank_by_account or {}

    def leaf_of(self, group, doctype, master):
        found = [l.name for l in self.leaves.values() if l.group == group and (doctype, master) in l.refs]
        assert len(found) <= 1, "unique (group, doctype, master) violated"
        return found[0] if found else None

    def allows(self, layer, leaf_name):
        leaf = self.leaves[leaf_name]
        for group, scope, listed in layer.targets:
            if leaf.group == group:
                return scope == ALL or (scope == ONLY and leaf_name in listed) or (scope == EXCEPT and leaf_name not in listed)
        return False

    def possible_leaves(self, layer, company):
        return [
            l.name for l in self.leaves.values()
            if l.company == company and not l.disabled and not self.groups[l.group].disabled and self.allows(layer, l.name)
        ]


def resolve(doctype, ctx, account, world):
    """(master, strength) or None."""
    if doctype in PARTY_DOCTYPES:
        return (ctx["party"], STRONG) if ctx.get("party_type") == doctype and ctx.get("party") else None
    if doctype == "Cost Center":
        return (ctx["cost_center"], STRONG) if ctx.get("cost_center") else None
    if doctype == "Project":
        return (ctx["project"], STRONG) if ctx.get("project") else None
    if doctype == "Bank Account":
        if ctx.get("bank_account"):
            return ctx["bank_account"], STRONG
        found = world.bank_by_account.get(account)
        return (found, WEAK) if found else None
    return None


def complete_layer(world, company, account, layer, explicit, ctx, stage="C", auto=False):
    """Returns (value or None, problem or None, deferred, filled by completion)."""
    if auto:
        explicit = None  # an automatic value is recomputed, never compared
    cands = []
    deferred = False
    for group, _scope, _listed in layer.targets:
        grp = world.groups[group]
        for doctype, behavior in grp.masters.items():
            if behavior == OFF:
                continue
            res = resolve(doctype, ctx, account, world)
            if res is None:
                continue
            master, strength = res
            if stage == "A" and doctype == "Cost Center" and ctx.get("will_split"):
                deferred = True  # the allocation splits the row later; step C derives each part
                continue
            cands.append((group, doctype, master, strength, world.leaf_of(group, doctype, master), behavior))

    if explicit:
        typed = world.leaves.get(explicit)
        if typed is None:
            return None, "unknown leaf", False, False
        for group, doctype, master, strength, leaf, behavior in cands:
            if behavior != CHECK or strength != STRONG:
                continue
            same_doctype = {name for (d, name) in typed.refs if d == doctype}
            if same_doctype and master not in same_doctype:
                return None, f"contradiction (a): {explicit} belongs to {sorted(same_doctype)}, the row has {doctype} {master}", False, False
            if typed.group == group and leaf and leaf != explicit:
                return None, f"contradiction (b): {master} has {leaf} in {group}, typed {explicit}", False, False
        value = explicit
    else:
        value = None
        for group, doctype, master, strength, leaf, behavior in cands:
            if leaf and behavior in (CHECK, FILL) and world.allows(layer, leaf):
                value = leaf
                break
        if value is None:
            resolved = [c for c in cands if c[3] == STRONG or c[4]]  # a weak source without a leaf is no source
            if resolved:
                policy = layer.policy()
                names = ", ".join(f"{c[1]} {c[2]}" for c in resolved)
                if policy == "default" and layer.default_leaf:
                    value = layer.default_leaf
                elif policy == "empty" and not layer.mandatory:
                    return None, None, deferred, False
                else:
                    return None, f"no usable Tafsili account for {names} (create or connect it)", deferred, False
            elif deferred:
                return None, None, True, False
            else:
                if layer.default_leaf:
                    value = layer.default_leaf
                elif layer.mandatory and layer.auto_single and all(all(b == OFF for b in world.groups[g].masters.values()) for g, _s, _l in layer.targets):
                    possible = world.possible_leaves(layer, company)
                    if len(possible) == 1:
                        value = possible[0]
                if value is None:
                    if layer.mandatory:
                        return None, "mandatory and no source can fill it", False, False
                    return None, None, False, False

    filled = not explicit
    leaf = world.leaves[value]
    if leaf.company != company:
        return None, "leaf of another company", False, False
    if leaf.disabled:
        return None, "leaf disabled", False, False
    if world.groups[leaf.group].disabled:
        return None, "group disabled", False, False
    if not world.allows(layer, value):
        return None, "leaf not allowed by the layer", False, False
    return value, None, False, filled


def complete(world, company, account, layers, explicit, ctx, stage="C", auto=frozenset(), keys_changed=True):
    """explicit: {layer: leaf}; auto: the layers whose explicit value was filled by an earlier completion.
    Returns (values, problem, deferred layers, layers filled by completion)."""
    values, deferred_layers, filled_layers = {}, [], []
    numbers = {l.number for l in layers}
    explicit = dict(explicit)
    for number in list(explicit):
        if number not in numbers:
            if stage == "A":
                return {}, f"account has no layer {number}", [], []
            explicit.pop(number)  # step C: a copy made by ERPNext (offsetting, split): the row's account does not take it
    for layer in sorted(layers, key=lambda l: l.number):
        keep = stage == "C" and not keys_changed and layer.number in auto and explicit.get(layer.number)
        value, problem, deferred, filled = complete_layer(
            world, company, account, layer, explicit.get(layer.number), ctx, stage, auto=layer.number in auto and not keep
        )
        if keep and not problem:
            filled = True  # a stored automatic value kept as it is (a repost reproduces it)
        if problem:
            return values, problem, deferred_layers, filled_layers
        if deferred:
            deferred_layers.append(layer.number)
        if value:
            values[layer.number] = value
            if filled:
                filled_layers.append(layer.number)
    return values, None, deferred_layers, filled_layers


def carry(world, company, account, layers, stored):
    """Step B: a stored value goes to a GL row only where that row's account has the layer and accepts the leaf."""
    by_number = {l.number: l for l in layers}
    out = {}
    for number, leaf in stored.items():
        layer = by_number.get(number)
        if layer and world.leaves[leaf].company == company and world.allows(layer, leaf):
            out[number] = leaf
    return out


# ---------------------------------------------------------------- the world of the cases

def build():
    persons = Group("G_PERSONS", masters={"Customer": CHECK, "Supplier": CHECK, "Employee": FILL})
    persons2 = Group("G_PERSONS2", masters={"Customer": CHECK})
    staff = Group("G_STAFF", masters={"Employee": CHECK})
    costs = Group("G_COST", masters={"Cost Center": CHECK})
    manual = Group("G_MANUAL")
    banks = Group("G_BANKS", masters={"Bank Account": CHECK})
    off = Group("G_OFF", masters={"Customer": OFF})
    disabled_group = Group("G_DIS", disabled=True, masters={"Customer": CHECK})
    leaves = [
        Leaf("L_ALI", "G_PERSONS", refs={("Customer", "Ali")}),
        Leaf("L_MOH", "G_PERSONS", refs={("Supplier", "Mohammad")}),
        Leaf("L_SEPEHR", "G_PERSONS", refs={("Customer", "Sepehr"), ("Supplier", "Sepehr")}),
        Leaf("L_EMP1", "G_PERSONS", refs={("Employee", "E1")}),
        Leaf("L_ALI2", "G_PERSONS2", refs={("Customer", "Ali")}),
        Leaf("L_S1", "G_STAFF", refs={("Employee", "E1"), ("Employee", "E1-old")}),
        Leaf("L_CC1", "G_COST", refs={("Cost Center", "Main")}),
        Leaf("L_CC2", "G_COST", refs={("Cost Center", "North")}),
        Leaf("L_CC_POOL", "G_COST", refs={("Cost Center", "Pool")}),
        Leaf("L_GEN", "G_MANUAL"),
        Leaf("L_GEN2", "G_MANUAL"),
        Leaf("L_UNLINKED", "G_PERSONS"),
        Leaf("L_OLD", "G_PERSONS", disabled=True, refs={("Customer", "Old")}),
        Leaf("L_OTHERCO", "G_PERSONS", company="C2"),
        Leaf("L_BANK1", "G_BANKS", refs={("Bank Account", "BA1")}),
        Leaf("L_BANK2", "G_BANKS"),
        Leaf("L_OFF", "G_OFF", refs={("Customer", "Ali")}),
        Leaf("L_DIS", "G_DIS", refs={("Customer", "Dora")}),
    ]
    return World([persons, persons2, staff, costs, manual, banks, off, disabled_group], leaves, bank_by_account={"ACC_BANK": "BA1"})


CASES = []


def case(name, layers, explicit, ctx, values=None, problem=None, account="ACC", company="C1", stage="C", deferred=None, auto=(), filled=None, keys_changed=True):
    CASES.append((name, layers, explicit, ctx, values, problem, account, company, stage, deferred, frozenset(auto), filled, keys_changed))


P = ("G_PERSONS", ALL, ())
P2 = ("G_PERSONS2", ALL, ())
ST = ("G_STAFF", ALL, ())
CC = ("G_COST", ALL, ())
GEN = ("G_MANUAL", ALL, ())
BK = ("G_BANKS", ALL, ())
ALI = {"party_type": "Customer", "party": "Ali"}
NOBODY = {"party_type": "Customer", "party": "Nobody"}

# derivation and the typed value
case("01 derive customer from party", [Layer(1, True, [P])], {}, ALI, {1: "L_ALI"})
case("02 master without a leaf, mandatory: refuse", [Layer(1, True, [P])], {}, NOBODY, None, "no usable Tafsili account")
case("03 master without a leaf, optional: empty", [Layer(1, False, [P])], {}, NOBODY, {})
case("04 typed equals derived", [Layer(1, True, [P])], {1: "L_ALI"}, ALI, {1: "L_ALI"})
case("05 typed leaf of another customer (a)", [Layer(1, True, [P])], {1: "L_SEPEHR"}, ALI, None, "contradiction (a)")
case("06 typed unlinked leaf in the same group while the master has a leaf (b)", [Layer(1, True, [P])], {1: "L_UNLINKED"}, ALI, None, "contradiction (b)")
case("07 typed supplier-only leaf on a customer row (b)", [Layer(1, True, [P])], {1: "L_MOH"}, ALI, None, "contradiction (b)")
case("08 typed unlinked leaf, master has none: accepted", [Layer(1, True, [P])], {1: "L_UNLINKED"}, NOBODY, {1: "L_UNLINKED"})
case("09 shared leaf, customer side", [Layer(1, True, [P])], {}, {"party_type": "Customer", "party": "Sepehr"}, {1: "L_SEPEHR"})
case("10 shared leaf, supplier side", [Layer(1, True, [P])], {}, {"party_type": "Supplier", "party": "Sepehr"}, {1: "L_SEPEHR"})
case("11 Fill only derives", [Layer(1, True, [P])], {}, {"party_type": "Employee", "party": "E1"}, {1: "L_EMP1"})
case("12 Fill only accepts another typed leaf", [Layer(1, True, [P])], {1: "L_ALI"}, {"party_type": "Employee", "party": "E1"}, {1: "L_ALI"})
case("13 an Off group behaves like a manual group: the connection is ignored", [Layer(1, True, [("G_OFF", ALL, ())])], {}, ALI, {1: "L_OFF"})
# alternative groups
case("14 two groups, master in both: first target wins", [Layer(1, True, [P, P2])], {}, ALI, {1: "L_ALI"})
case("15 targets reversed: the other first", [Layer(1, True, [P2, P])], {}, ALI, {1: "L_ALI2"})
case("16 typed leaf of the second group equals its candidate: accepted", [Layer(1, True, [P, P2])], {1: "L_ALI2"}, ALI, {1: "L_ALI2"})
case("17 Only Selected hides the first group's leaf: the second group is used (no dead end)", [Layer(1, True, [("G_PERSONS", ONLY, ("L_MOH",)), P2])], {}, ALI, {1: "L_ALI2"})
case("18 Only Selected hides the only leaf: refuse with the reason", [Layer(1, True, [("G_PERSONS", ONLY, ("L_MOH",))])], {}, ALI, None, "no usable Tafsili account")
# default leaf and the per-layer setting
case("19 no master applies: the default fills", [Layer(1, True, [GEN], default_leaf="L_GEN")], {}, {}, {1: "L_GEN"})
case("20 master without a leaf, setting refuse: the default is NOT used", [Layer(1, True, [P, GEN], default_leaf="L_GEN")], {}, NOBODY, None, "no usable Tafsili account")
case("21 master without a leaf, setting default: the default is used", [Layer(1, True, [P, GEN], default_leaf="L_GEN", if_no_leaf="default")], {}, NOBODY, {1: "L_GEN"})
case("22 master without a leaf, optional layer, setting empty", [Layer(1, False, [P], if_no_leaf="empty")], {}, NOBODY, {})
case("23 round-off row with a cost center that has no leaf, setting default (the walkthrough)", [Layer(1, True, [CC, GEN], default_leaf="L_GEN", if_no_leaf="default")], {}, {"cost_center": "South"}, {1: "L_GEN"})
case("24 no master, no default, several possible leaves, mandatory: refuse", [Layer(1, True, [GEN])], {}, {}, None, "mandatory and no source")
case("25 manual group with exactly one possible leaf: filled", [Layer(1, True, [("G_MANUAL", ONLY, ("L_GEN",))])], {}, {}, {1: "L_GEN"})
case("26 the same with the layer option off: refuse", [Layer(1, True, [("G_MANUAL", ONLY, ("L_GEN",))], auto_single=False)], {}, {}, None, "mandatory and no source")
case("27 a connected group with one possible leaf is never auto-filled", [Layer(1, True, [P2])], {}, {"party_type": "Supplier", "party": "Mohammad"}, None, "mandatory and no source")
case("28 optional, no master, no default: empty", [Layer(1, False, [GEN])], {}, {}, {})
# cost center
case("29 cost center derives", [Layer(1, True, [CC])], {}, {"cost_center": "North"}, {1: "L_CC2"})
case("30 cost center without a leaf: refuse", [Layer(1, True, [CC])], {}, {"cost_center": "South"}, None, "no usable Tafsili account")
case("31 row without a cost center, mandatory: nothing can fill it", [Layer(1, True, [CC])], {}, {}, None, "mandatory and no source")
case("32 typed cost-center leaf contradicts the row's cost center", [Layer(1, True, [CC])], {1: "L_CC2"}, {"cost_center": "Main"}, None, "contradiction (a)")
case("33 allocation, step A: the cost-center layer is deferred, not refused", [Layer(1, True, [CC])], {}, {"cost_center": "Pool", "will_split": True}, {}, None, stage="A", deferred=[1])
case("34 allocation, step C on a part: derived from the part's own cost center", [Layer(1, True, [CC])], {}, {"cost_center": "North"}, {1: "L_CC2"})
case("35 allocation, a typed leaf of the pooled center reaches a part: contradiction at C", [Layer(1, True, [CC])], {1: "L_CC_POOL"}, {"cost_center": "North"}, None, "contradiction (a)")
# two layers
case("36 two layers: person from the party, cost center from the row", [Layer(1, True, [P]), Layer(2, True, [CC])], {}, {**ALI, "cost_center": "Main"}, {1: "L_ALI", 2: "L_CC1"})
case("37 step A: a typed value in a layer the account lacks is refused", [Layer(1, True, [P])], {2: "L_CC1"}, {}, None, "no layer 2", stage="A")
# validity
case("38 derived leaf disabled: refuse", [Layer(1, True, [P])], {}, {"party_type": "Customer", "party": "Old"}, None, "leaf disabled")
case("39 typed leaf of another company", [Layer(1, True, [P])], {1: "L_OTHERCO"}, {}, None, "another company")
case("40 typed leaf outside the layer's groups", [Layer(1, True, [P])], {1: "L_CC1"}, {}, None, "not allowed")
case("41 derived leaf in a disabled group: refuse", [Layer(1, True, [("G_DIS", ALL, ())])], {}, {"party_type": "Customer", "party": "Dora"}, None, "group disabled")
# bank: weak source from the account
case("42 bank leaf from the account (the Moein has one Bank Account)", [Layer(1, True, [BK])], {}, {}, {1: "L_BANK1"}, None, account="ACC_BANK")
case("43 typed leaf of another bank on that Moein: allowed (the account lookup is weak)", [Layer(1, True, [BK])], {1: "L_BANK2"}, {}, {1: "L_BANK2"}, None, account="ACC_BANK")
case("44 the voucher's own bank account is strong: a typed other bank contradicts it", [Layer(1, True, [BK])], {1: "L_BANK2"}, {"bank_account": "BA1"}, None, "contradiction (b)", account="ACC_BANK")
case("45 an account with no Bank Account and two bank leaves: nothing fills a mandatory layer", [Layer(1, True, [BK])], {}, {}, None, "mandatory and no source", account="ACC_OTHER")
# employees and parties of a doctype the group does not connect
case("46 re-hired employee: both records resolve to the one staff leaf", [Layer(1, True, [ST])], {}, {"party_type": "Employee", "party": "E1-old"}, {1: "L_S1"})
case("47 a supplier on a layer whose group connects customers only: no source, no wrong auto-fill", [Layer(1, True, [P2])], {}, {"party_type": "Supplier", "party": "Mohammad"}, None, "mandatory and no source")
case("48 optional layer, typed equals the master's leaf", [Layer(1, False, [P])], {1: "L_ALI"}, ALI, {1: "L_ALI"})
case("49 a manual General leaf typed on a person row in a mixed layer: accepted", [Layer(1, True, [P, GEN])], {1: "L_GEN"}, ALI, {1: "L_GEN"})
case("50 mixed layer, the person group is tried before General when it comes first", [Layer(1, True, [GEN, P])], {}, ALI, {1: "L_ALI"})
case("51 typed leaf linked to another customer, the row's master has no leaf (a)", [Layer(1, True, [P])], {1: "L_SEPEHR"}, NOBODY, None, "contradiction (a)")
case("52 memorandum row: empty context, optional layer", [Layer(1, False, [P])], {}, {}, {})
case("53 memorandum row: empty context, mandatory layer: the user must type it", [Layer(1, True, [P])], {}, {}, None, "mandatory and no source")


CARRY_CASES = []


def carry_case(name, account_layers, stored, expected):
    CARRY_CASES.append((name, account_layers, stored, expected))


# copies, amendments, splits (the automatic marker)
case("54 a copied row: the automatic leaf of the old party is recomputed for the new party", [Layer(1, True, [P])], {1: "L_ALI"}, {"party_type": "Supplier", "party": "Mohammad"}, {1: "L_MOH"}, auto=[1], filled=[1])
case("55 the same copy with a typed leaf (no marker): contradiction", [Layer(1, True, [P])], {1: "L_ALI"}, {"party_type": "Customer", "party": "Sepehr"}, None, "contradiction")
case("56 automatic value, the party is gone, optional layer: dropped", [Layer(1, False, [P])], {1: "L_ALI"}, {}, {}, auto=[1])
case("57 automatic value, the party is gone, mandatory layer: refuse", [Layer(1, True, [P])], {1: "L_ALI"}, {}, None, "mandatory and no source", auto=[1])
case("58 step C: a value in a layer the row's account lacks is dropped (an offsetting copy)", [Layer(1, True, [P])], {1: "L_ALI", 2: "L_CC1"}, ALI, {1: "L_ALI"}, stage="C")
case("59 step A: the same value is refused (a user error)", [Layer(1, True, [P])], {1: "L_ALI", 2: "L_CC1"}, ALI, None, "no layer 2", stage="A")
case("60 allocation, step C: the split copy of an automatic pooled leaf is recomputed from the part", [Layer(1, True, [CC])], {1: "L_CC_POOL"}, {"cost_center": "North"}, {1: "L_CC2"}, auto=[1], filled=[1])
case("61 allocation, step A: a stale automatic value is not kept for an allocated cost center", [Layer(1, True, [CC])], {1: "L_CC_POOL"}, {"cost_center": "Pool", "will_split": True}, {}, stage="A", deferred=[1], auto=[1])
case("62 a typed layer next to an automatic one still contradicts the row's cost center", [Layer(1, True, [P]), Layer(2, True, [CC])], {1: "L_ALI", 2: "L_CC1"}, {**ALI, "cost_center": "North"}, None, "contradiction", auto=[1])

case("63 a repost with unchanged keys keeps the stored automatic leaf even though the master was relinked", [Layer(1, True, [P2, P])], {1: "L_ALI"}, ALI, {1: "L_ALI"}, stage="C", auto=[1], keys_changed=False)
case("64 the same row when the keys changed (an allocation part, an offsetting copy) is recomputed", [Layer(1, True, [P2, P])], {1: "L_ALI"}, ALI, {1: "L_ALI2"}, stage="C", auto=[1], keys_changed=True)

carry_case("B1 an income row's leaf goes to the income row", [Layer(1, True, [P])], {1: "L_ALI"}, {1: "L_ALI"})
carry_case("B2 a deferral pair: the other account has no such layer: nothing is carried", [], {1: "L_ALI"}, {})
carry_case("B3 the other account accepts only other groups: nothing is carried", [Layer(1, True, [CC])], {1: "L_ALI"}, {})
carry_case("B4 the other account has the same layer: carried", [Layer(1, False, [P, GEN])], {1: "L_ALI"}, {1: "L_ALI"})


def main():
    world = build()
    failures = 0
    for name, layers, explicit, ctx, ev, ep, account, company, stage, edef, auto, efilled, keys_changed in CASES:
        values, problem, deferred, filled = complete(world, company, account, layers, explicit, ctx, stage, auto, keys_changed)
        ok = (ep is None and problem is None and values == (ev or {})) or (ep is not None and problem and ep in problem)
        if edef is not None and deferred != edef:
            ok = False
        if ok and ep is None and efilled is not None and sorted(filled) != sorted(efilled):
            ok = False
        if not ok:
            failures += 1
        shown = f"REFUSED: {problem}" if problem else f"{values}" + (f" deferred={deferred}" if deferred else "") + (f" auto={filled}" if filled else "")
        print(f"{'ok  ' if ok else 'FAIL'} {name:<100} -> {shown}")
    for name, layers, stored, expected in CARRY_CASES:
        got = carry(world, "C1", "ACC", layers, stored)
        ok = got == expected
        if not ok:
            failures += 1
        print(f"{'ok  ' if ok else 'FAIL'} {name:<100} -> {got}")
    print(f"\n{len(CASES) + len(CARRY_CASES)} cases, {failures} unexpected")
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
