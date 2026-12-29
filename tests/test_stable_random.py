"""StableRandom gives repeatable numbers inside the requested range."""

import pytest

from network_incident_mcp.stable_random import StableRandom


def test_same_seed_gives_same_numbers():
    a, b = StableRandom(7), StableRandom(7)
    assert [a.randint(1, 100) for _ in range(50)] == [b.randint(1, 100) for _ in range(50)]


def test_randint_stays_in_range_and_reaches_both_ends():
    rng = StableRandom(1)
    values = {rng.randint(3, 6) for _ in range(1000)}
    assert values == {3, 4, 5, 6}


def test_choice_can_pick_every_item():
    rng = StableRandom(1)
    items = ["a", "b", "c"]
    assert {rng.choice(items) for _ in range(300)} == set(items)


def test_choice_rejects_an_empty_sequence():
    with pytest.raises(ValueError):
        StableRandom(1).choice([])
