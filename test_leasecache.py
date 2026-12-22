import random

import pytest

from leasecache import Rules, World, check, herd, moves, problem, start

HOME, AWAY = World(), World(away=True)


def test_without_any_rule_an_old_value_can_stay():
    found, _ = check(Rules(lease=False, log=False), World(crashes=False, writers=1, readers=1))
    story = found["old value forever"].story
    assert len(story) == 5
    assert "nothing" in story[0] and "reads version 0" in story[1] and "puts version 0" in story[-1]


def test_a_lease_stops_the_race_but_not_the_crash():
    assert not check(Rules(lease=True, log=False), World(crashes=False))[0]
    found, _ = check(Rules(lease=True, log=False), HOME)
    assert any("dies" in line for line in found["old value forever"].story)


def test_the_log_stops_the_crash_but_not_the_race():
    found, _ = check(Rules(lease=False, log=True), World(crashes=False))
    assert "old value forever" in found


def test_both_rules_are_enough_in_one_region():
    found, situations = check(Rules(), HOME)
    assert not found and situations > 1000


def test_a_second_region_needs_the_marker():
    found, _ = check(Rules(), AWAY)
    assert set(found) == {"own write not visible"}


def test_the_marker_has_the_hole_that_the_paper_admits():
    """It is enough as long as there is only one write at a time."""
    assert not check(Rules(marker="flag"), World(away=True, writers=1))[0]
    found, _ = check(Rules(marker="flag"), AWAY)
    story = found["own write not visible"].story
    assert set(found) == {"own write not visible"}
    assert any("deletes the entry and the marker" in line for line in story)


def test_counting_the_markers_closes_it():
    assert not check(Rules(marker="count"), AWAY)[0]


@pytest.mark.parametrize(
    "rules", [Rules(), Rules(lease=False), Rules(marker="flag"), Rules(marker="count")]
)
@pytest.mark.parametrize("world", [HOME, AWAY])
def test_random_walks_agree_with_the_search(rules, world):
    """A different way to look for problems. It must not find one that the search says is impossible."""
    allowed, rng = set(check(rules, world)[0]), random.Random(0)
    seen = set()
    for _ in range(3000):
        s = start(world)
        while True:
            following = list(moves(s, rules, world))
            seen.add(problem(s, not following))
            if not following:
                break
            s = rng.choice(following)[1]
    assert seen - {None} <= allowed


def test_every_story_can_be_replayed():
    for rules in (Rules(lease=False, log=False), Rules(marker="flag"), Rules(log=False)):
        for world in (HOME, AWAY):
            for kind, finding in check(rules, world)[0].items():
                s = start(world)
                for line in finding.story:
                    s = dict(moves(s, rules, world))[line]
                assert problem(s, not list(moves(s, rules, world))) == kind


def test_the_herd():
    plain, lease, old = (herd(way, seconds=20) for way in ("plain", "lease", "lease and old"))
    assert plain.queries > 20 * lease.queries and plain.peak > 20 and lease.peak <= 3
    assert old.waited < lease.waited and old.old > lease.old
    with pytest.raises(ValueError):
        herd("fast")
