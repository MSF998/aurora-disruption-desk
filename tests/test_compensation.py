import pytest
from app.tools.compensation import arrival_delay_minutes, calculate_compensation as calc


def eur(*a, **k):
    return calc(*a, **k)["eur_per_passenger"]


@pytest.mark.parametrize("delay,amount", [(145, 200), (305, 400)])
def test_cancellation_rerouted(delay, amount):
    assert eur(1887, "cancellation", "CREW", delay, True) == amount


@pytest.mark.parametrize("cause", ["WX"])
def test_extraordinary(cause):
    assert eur(1887, "cancellation", cause, 600, True) == 0


def test_unknown_cause():
    r = calc(1887, "cancellation", None, None, False)
    assert r["eur_per_passenger"] is None and r["eligible"] is None
