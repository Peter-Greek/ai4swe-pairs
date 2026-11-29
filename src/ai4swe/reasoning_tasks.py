"""Reasoning suite v1. Definitions are distinct from the completed starter study."""
from __future__ import annotations

import json

from . import reasoning_cases

VERSION = "reasoning-1"
SPECS = (
    ("reason-portfolio", "choose_projects", "projects, budget", "portfolio_cases", """
Implement choose_projects(projects, budget) in solution.py. Solve the exact dependency-constrained
portfolio problem; a greedy approximation is insufficient. Return {"ids": sorted selected IDs,
"cost": total cost, "value": total value}. Each project has a unique nonempty ASCII id, nonnegative
integer cost, integer value (possibly negative), requires (IDs that must also be selected), and
conflicts (IDs that cannot coexist). All referenced IDs exist. Conflicts are effectively symmetric
even when listed on only one project. Prerequisite cycles are allowed: selecting one member may
force the whole cycle. A project that conflicts with a prerequisite cannot be selected.

Budget is a nonnegative integer. Choose a feasible subset with maximum total value; break ties by
minimum cost, then by the lexicographically smallest tuple of sorted IDs using Python string order.
The empty subset is feasible and participates in ties. Zero-cost and zero/negative-value projects
still obey all rules. Input order must not affect the answer. Do not mutate any input. Inputs have
at most 18 projects and otherwise obey this schema. Use only the Python standard library. Public
tests are examples, not the full contract. Private tests include independent seeded exact oracles,
closure, cycles, asymmetric conflicts, greedy counterexamples and deterministic tie-breaking.
"""),
    ("reason-route", "minimum_trip_cost", "graph, prices, capacity, start, end, initial_fuel, coupon", "route_cases", """
Implement minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon) in solution.py.
Return the minimum integer money needed to reach end, or None if impossible. This is a directed graph:
graph[u] lists [destination, fuel_required] edges. Travel costs no money but consumes that fuel.
Buying one unit at node u costs prices[u]; None means that node sells no fuel. Fuel is integral,
never exceeds capacity, and need not be zero at the destination. You begin at start with initial_fuel.

If coupon is True, you may once refill to full for free at any node that sells fuel, even a zero-price
node. It is optional; the algorithm must choose when to use it. A coupon cannot be used at a None
station. You can buy partially, revisit nodes, and traverse zero-fuel edges and cycles. All costs and
edge fuel requirements are nonnegative integers; duplicate edges are allowed. Capacity is 0..25,
initial_fuel is 0..capacity, there are 1..60 nodes, and all endpoints are valid. Start=end returns 0.
Do not mutate inputs. Avoid searches that track only a node or commit to a cheapest next station:
fuel and coupon availability change the reachable future. Use the standard library. Hidden tests
include independent finite-state oracles, unreachable cases, zero-cost cycles and larger graphs.
"""),
    ("reason-ledger", "replay_ledger", "balances, events", "ledger_cases", """
Implement replay_ledger(balances, events) in solution.py. Return {"balances": final balances,
"statuses": one status per event in replay order}. Replay order is ascending (seq,id), stable for
equal keys. Balances map account strings to nonnegative integer amounts. Events have a string id,
integer seq and kind. A transfer also has src,dst,amount. A reverse also has target (an event id).

An event's first occurrence in replay order reserves its id even if rejected. Every later occurrence
of that id is "duplicate" and has no effect. A transfer is "applied" only if both accounts exist,
src!=dst, amount>0, and src can cover amount. Otherwise it is "rejected", atomically, with no changes.
A reverse is "applied" only if target is a previously applied, not yet reversed transfer and that
transfer's destination currently has enough funds to return the entire amount to its source.
It reverses exactly that transfer and marks the target reversed. Rejected reversals leave the target
eligible for a later reversal under a different event id. Reversals cannot reverse reversals, rejected
transfers, duplicates, unknown IDs or future events. Rejections and duplicates never change balances.

Statuses are exactly "applied", "rejected" or "duplicate". Initial input order affects only stable
ties; do not mutate balances, events or nested objects. All inputs obey this schema; transfer amounts
may be zero or negative and account references may be unknown. At most 2,000 events and 30 accounts.
Use the standard library. Hidden checks cover replay order, failed reversal retries, idempotency,
conservation, atomicity and seeded independent replay scenarios.
"""),
    ("reason-packages", "resolve_packages", "catalog, roots", "package_cases", """
Implement resolve_packages(catalog, roots) in solution.py. Catalog maps package names to records
{"version": positive integer, "deps": [[name, inclusive_min, inclusive_max], ...]}. Versions within a
package are unique but records and requirements need not be sorted. Roots is a list of requirements
in the same [name,min,max] form. Choose one version per selected package satisfying every root and
every dependency of every selected version, globally; intersect repeated requirements rather than
resolving them independently. A missing package/version can make a choice impossible. Cyclic and
self dependencies are allowed if the chosen versions satisfy all constraints.

Select exactly the transitive dependency closure reachable from roots for that assignment; no
unrelated packages. Return a {package:version} mapping, or None when unsatisfiable. Among feasible
assignments first minimize the number of selected packages; then lexicographically maximize the
version vector over ALL catalog names in ascending Python string order, using 0 for an absent name.
Thus a higher root version is not always better when it introduces extra dependencies. Empty roots
return {}. All bounds are positive integers with min<=max. Catalog has at most 8 packages with at
most 4 versions each, at most 4 dependencies per version and 8 root requirements. Do not mutate any
inputs. Use the standard library. Hidden checks use independent exhaustive assignment oracles,
conflicting transitive bounds, cycles, backtracking traps and tie-breaking cases.
"""),
)


def build(Task):
    tasks = {}
    for identifier, entrypoint, args, factory, specification in SPECS:
        public, private = getattr(reasoning_cases, factory)()
        examples = json.dumps(public, indent=2)
        tasks[identifier] = Task(identifier, "coding", specification.strip(), {}, {},
                                 files={"solution.py": f"def {entrypoint}({args}):\n    raise NotImplementedError('implement the contract')\n"},
                                 public_tests="# Public JSON function-call examples (controller compares answers).\n" + examples,
                                 suite=VERSION, entrypoint=entrypoint, public_cases=public, private_cases=private)
    return tasks
