import pytest

from app.tools.compensation import arrival_delay_minutes, calculate_compensation as calc


def eur(*a, **k):
    return calc(*a, **k)["eur_per_passenger"]


@pytest.mark.parametrize("km,band,base", [(1500, "A", 250), (1500.1, "B", 400), (3500, "B", 400), (3501, "C", 600)])
def test_bands(km, band, base):
    r = calc(km, "cancellation", "TECH", None, False)
    assert (r["band"], r["eur_per_passenger"], r["provisional"]) == (band, base, True)


@pytest.mark.parametrize("delay,amount", [(145, 200), (180, 200), (181, 400), (305, 400)])
def test_cancellation_rerouted(delay, amount):
    assert eur(1887, "cancellation", "CREW", delay, True) == amount


@pytest.mark.parametrize("cause", ["WX", "ATC", "SEC", "BIRD", "MED"])
def test_extraordinary(cause):
    assert eur(1887, "cancellation", cause, 600, True) == 0


def test_unknown_cause():
    r = calc(1887, "cancellation", None, None, False)
    assert r["eur_per_passenger"] is None and r["eligible"] is None


def test_notice():
    assert eur(1887, "cancellation", "OPS", None, False, notice_days=14) == 0
    assert eur(1887, "cancellation", "OPS", None, False, notice_days=13.9) == 400


@pytest.mark.parametrize("km,delay,rerouted,amount", [
    (1887, 179, False, 0), (1887, 180, False, 400), (1887, 180, True, 200),
    (5000, 200, False, 300), (5000, 240, False, 600), (5000, 240, True, 300)])
def test_delay(km, delay, rerouted, amount):
    assert eur(km, "delay", "TECH", delay, rerouted) == amount


def test_total():
    assert calc(1887, "cancellation", "TECH", 305, True, passengers=3)["eur_total"] == 1200


def test_minutes_across_offsets():
    assert arrival_delay_minutes("2026-12-10T16:00:00+00:00", "2026-12-10T19:35:00+01:00") == 155
