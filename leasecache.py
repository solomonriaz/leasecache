"""A cache in front of a database, checked in every possible order of events.

The recipe sounds easy. To read, look into the cache, and if nothing is there, ask the database and
put the answer into the cache. To write, change the database and delete the entry from the cache. With
two people doing this at the same time, an old value can end up in the cache and stay there forever.

"Scaling Memcache at Facebook" (Nishtala et al., NSDI 2013) describes the extra rules that prevent
this. Here every rule can be switched off, and a search through all possible orders of events finds
the shortest story in which something goes wrong.
"""

from __future__ import annotations

import heapq
import random
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple


@dataclass(frozen=True)
class Rules:
    lease: bool = (
        True  # an answer may enter the cache only if nobody has written since the question
    )
    log: bool = True  # deletes also come from the log of the database, not only from the writers
    marker: str = (
        "no"  # "flag" or "count": reads go to the main database while a write is on its way
    )


@dataclass(frozen=True)
class World:
    away: bool = False  # a second region, whose database is a copy that lags behind
    crashes: bool = True  # writers may die in the middle of their work
    writers: int = 2
    readers: int = 2


class Reader(NamedTuple):
    step: str = "start"
    main: bool = True  # which database it is going to ask
    value: int = 0
    owed: int = 0  # it has to see at least this version, because that write was over when it began


class State(NamedTuple):
    main: int = 0  # the version in the main database
    copy: int = 0  # the version in the copy of the second region
    lag: tuple[int, ...] = ()  # versions on their way to the copy
    deletes: int = 0  # deletes that the log still has to send
    cached: int | None = None
    lease: int = 0  # who may fill the cache, 0 for nobody
    marker: int = 0
    writers: tuple[tuple[str, int], ...] = ()  # step, version
    readers: tuple[Reader, ...] = ()
    seen: tuple[int, int] = (0, 0)  # what the latest reader saw, and what it had to see at least


def start(world: World) -> State:
    return State(writers=(("start", 0),) * world.writers, readers=(Reader(),) * world.readers)


def moves(s: State, rules: Rules, world: World) -> Iterator[tuple[str, State]]:
    """Everything that can happen next."""
    for i, (step, version) in enumerate(s.writers):

        def writer(step: str, version: int = version, i: int = i, **changes) -> State:
            return s._replace(
                writers=(*s.writers[:i], (step, version), *s.writers[i + 1 :]), **changes
            )

        name = f"writer {i + 1}"
        if step == "start" and world.away and rules.marker != "no":
            marker = s.marker + 1 if rules.marker == "count" else 1
            yield f"{name} sets the marker", writer("marked", marker=marker)
        elif step in ("start", "marked"):
            new = s.main + 1
            changes = {"lag": (*s.lag, new)} if world.away else {"deletes": s.deletes + rules.log}
            yield f"{name} changes the main database to version {new}", writer("written", new, main=new, **changes)  # fmt: skip
        elif step == "written":
            yield f"{name} deletes the entry in the cache", writer("done", cached=None, lease=0)
            if world.crashes:
                yield f"{name} dies before it can delete the entry", writer("dead")
    if s.lag:
        copied = s._replace(copy=s.lag[0], lag=s.lag[1:], deletes=s.deletes + rules.log)
        yield f"version {s.lag[0]} arrives at the copy", copied
    if s.deletes:
        marker = 0 if rules.marker == "flag" else max(s.marker - 1, 0)
        gone = s._replace(deletes=s.deletes - 1, cached=None, lease=0, marker=marker)
        yield "the log deletes the entry" + (" and the marker" if s.marker > marker else ""), gone
    for i, reader in enumerate(s.readers):

        def read(reader: Reader, i: int = i, **changes) -> State:
            if reader.step == "done":
                changes["seen"] = (reader.value, reader.owed)
            return s._replace(readers=(*s.readers[:i], reader, *s.readers[i + 1 :]), **changes)

        name = f"reader {i + 1}"
        if reader.step == "start":
            owed = max([version for step, version in s.writers if step == "done"], default=0)
            if s.cached is not None:
                yield f"{name} finds version {s.cached} in the cache", read(Reader("done", value=s.cached, owed=owed))  # fmt: skip
            else:
                main = not world.away or s.marker > 0
                where = "main database" if main else "copy"
                # Someone else's lease runs out after a while, so a new one can always be given.
                yield f"{name} finds nothing and turns to the {where}", read(Reader("ask", main, owed=owed), lease=i + 1 if rules.lease else 0)  # fmt: skip
        elif reader.step == "ask":
            value = s.main if reader.main else s.copy
            yield f"{name} reads version {value} there", read(reader._replace(step="fill", value=value))  # fmt: skip
        elif reader.step == "fill":
            done = reader._replace(step="done")
            if not rules.lease:
                yield f"{name} puts version {reader.value} into the cache", read(done, cached=reader.value)  # fmt: skip
            elif s.lease == i + 1:
                yield f"{name} puts version {reader.value} into the cache", read(done, cached=reader.value, lease=0)  # fmt: skip
            else:
                yield f"{name} may not fill the cache any more", read(done)


def problem(s: State, over: bool) -> str | None:
    if s.seen[0] < s.seen[1]:
        return "own write not visible"
    if over and s.cached not in (None, s.main):
        return "old value forever"
    return None


class Finding(NamedTuple):
    problem: str
    story: list[str]


def check(rules: Rules, world: World) -> tuple[dict[str, Finding], int]:
    """Goes through all orders of events, the short ones first. Returns the shortest story for every
    kind of problem, and the number of different situations."""
    first = start(world)
    came_from: dict[State, tuple[State, str] | None] = {first: None}
    queue, found = deque([first]), {}
    while queue:
        s = queue.popleft()
        following = list(moves(s, rules, world))
        kind = problem(s, not following)
        if kind and kind not in found:
            story, at = [], s
            while came_from[at]:
                at, label = came_from[at]
                story.append(label)
            found[kind] = Finding(kind, story[::-1])
        for label, new in following:
            if new not in came_from:
                came_from[new] = (s, label)
                queue.append(new)
    return found, len(came_from)


class Load(NamedTuple):
    queries: int  # how often the database was asked
    peak: int  # the most queries that ran at the same time
    waited: float  # mean waiting time of a reader in seconds
    old: float  # share of readers who got a value that was already replaced


def herd(way: str, readers: float = 1000, writes: float = 1.0, query: float = 0.05, seconds: float = 60, seed: int = 0) -> Load:  # fmt: skip
    """One popular entry that many read while it keeps changing. `way` is "plain", "lease" (the first
    one asks the database, the others try again after 10 ms) or "lease and old" (the others take the
    value that was just deleted)."""
    if way not in ("plain", "lease", "lease and old"):
        raise ValueError(way)
    rng, events, number = random.Random(seed), [], 0

    def plan(time: float, kind: str, *more) -> None:
        nonlocal number
        number += 1
        heapq.heappush(events, (time, number, kind, more))

    time = 0.0
    while (time := time + rng.expovariate(readers)) < seconds:
        plan(time, "read", time)
    time = 0.0
    while (time := time + rng.expovariate(writes)) < seconds:
        plan(time, "write")
    cached, latest, version, lease = 0, 0, 0, None
    queries = running = peak = arrived = old = 0
    waited = 0.0
    while events:
        time, _, kind, more = heapq.heappop(events)
        if kind == "write":
            version += 1
            cached = lease = None
        elif kind == "read":
            begin = more[0]
            if cached is None and way != "plain" and lease is not None:
                if way == "lease":
                    plan(time + 0.01, "read", begin)
                    continue
                answer = latest
            elif cached is None:
                queries += 1
                running += 1
                peak = max(peak, running)
                lease = queries
                plan(time + query, "answer", begin, version, queries)
                continue
            else:
                answer = cached
            arrived += 1
            waited += time - begin
            old += answer < version
        else:
            begin, answer, mine = more
            running -= 1
            if way == "plain" or lease == mine:
                cached, latest, lease = answer, answer, None
            arrived += 1
            waited += time - begin
            old += answer < version
    return Load(queries, peak, waited / arrived, old / arrived)
