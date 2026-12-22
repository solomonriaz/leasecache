"""Every combination of rules in two worlds, and the load of a popular entry. Writes results.json."""

import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import product

from leasecache import Rules, World, check, herd

WORLDS = {
    "one region": World(crashes=False),
    "one region, writers may die": World(),
    "second region": World(away=True, crashes=False),
    "second region, writers may die": World(away=True),
}


def one(job):
    rules, name = job
    found, situations = check(rules, WORLDS[name])
    return {**asdict(rules), "world": name, "situations": situations, "problems": {k: f.story for k, f in found.items()}}  # fmt: skip


if __name__ == "__main__":
    rules = [
        Rules(a, b, c) for a, b, c in product((False, True), (False, True), ("no", "flag", "count"))
    ]
    jobs = [(r, w) for r, w in product(rules, WORLDS) if r.marker == "no" or WORLDS[w].away]
    with ProcessPoolExecutor() as pool:
        table = list(pool.map(one, jobs))
        loads = list(pool.map(herd, ("plain", "lease", "lease and old")))
    for row in table:
        print(
            {k: v if k != "problems" else {p: len(s) for p, s in v.items()} for k, v in row.items()}
        )
    herds = [
        {"way": w, **load._asdict()} for w, load in zip(("plain", "lease", "lease and old"), loads)
    ]
    for row in herds:
        print(row)
    best = next(r for r in table if r["marker"] == "flag" and r["lease"] and r["log"] and "die" not in r["world"])  # fmt: skip
    print("\n".join(best["problems"]["own write not visible"]))
    with open("results.json", "w") as file:
        json.dump({"rules": table, "herd": herds}, file, indent=2)
