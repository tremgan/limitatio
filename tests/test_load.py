"""The snapshot month is caller input, and the one field that decides what the
site serves.

`store.CURRENT` is `ORDER BY month DESC` over TEXT. That is the chronological
order only while every month is YYYY-MM, so a malformed one does not merely
store badly -- it outranks every real month and becomes what is served. Checked
without a database, because `load` refuses before it touches the connection.
"""

import pytest
from conftest import load_module

MONTH = load_module().MONTH

BAD = [
    "pred-check",      # an artifact named by --out: sorts above every real month
    "2026-13",         # not a month
    "2026-00",
    "2026-1",          # unpadded: sorts below 2026-09
    "",
    "2026-12 ",
    "current",
]


@pytest.mark.parametrize("month", BAD)
def test_a_month_that_is_not_yyyy_mm_is_refused(month):
    """`conn=None` is safe: the guard runs before the cursor is opened, so a
    TypeError here would mean the check moved after the write."""
    with pytest.raises(ValueError, match="YYYY-MM"):
        load_module().load([], month, None)


@pytest.mark.parametrize("month", ["2026-12", "2026-01", "2099-09"])
def test_a_real_month_gets_past_the_guard(month):
    """Past the guard and into the database call, which `None` then fails --
    the point is that the refusal above is the month and not the records."""
    with pytest.raises(AttributeError):
        load_module().load([], month, None)


def test_the_lexical_order_the_guard_protects():
    """Why the shape matters, not merely that it is checked. `store.CURRENT`
    takes the max of this column, so loosening the regex re-opens the hole."""
    months = ["2026-09", "2026-10", "2026-12", "pred-check"]
    assert max(months) == "pred-check", "a non-month sorts above every real one"
    assert max(m for m in months if MONTH.match(m)) == "2026-12"
