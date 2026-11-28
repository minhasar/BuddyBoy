"""Pure logic for "remind me to..." reminders."""

from buddy import reminders


def test_add_assigns_an_id_and_sorts_by_when():
    items = reminders.add([], "water the sprout", 200.0)
    items = reminders.add(items, "stretch", 100.0)
    assert [r["text"] for r in items] == ["stretch", "water the sprout"]
    assert items[0]["id"] != items[1]["id"]
    assert all(r["id"] for r in items)


def test_remove_drops_only_the_matching_id():
    items = reminders.add([], "a", 100.0)
    items = reminders.add(items, "b", 200.0)
    kept_id = items[0]["id"]
    removed_id = items[1]["id"]
    after = reminders.remove(items, removed_id)
    assert [r["id"] for r in after] == [kept_id]


def test_remove_an_unknown_id_changes_nothing():
    items = reminders.add([], "a", 100.0)
    assert reminders.remove(items, "no-such-id") == items


def test_due_only_returns_reminders_whose_time_has_come():
    items = reminders.add([], "past", 100.0)
    items = reminders.add(items, "future", 999_999.0)
    assert [r["text"] for r in reminders.due(items, 500.0)] == ["past"]
    assert reminders.due(items, 50.0) == []


def test_due_is_soonest_first():
    items = reminders.add([], "second", 200.0)
    items = reminders.add(items, "first", 100.0)
    assert [r["text"] for r in reminders.due(items, 1000.0)] == ["first", "second"]
