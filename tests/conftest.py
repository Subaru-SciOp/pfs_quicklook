from types import SimpleNamespace

import pytest


class FakeRegistry:
    """Visit records of a Butler registry, served by the fake Butlers it builds

    Attributes
    ----------
    reachable : bool
        If False, building a Butler raises ConnectionError, as a registry
        that cannot be reached does.
    open_butlers : int
        Butlers built and not yet closed
    """

    def __init__(self):
        self.records = []
        self.reachable = True
        self.open_butlers = 0

    def observe(self, visit, begin_utc, seconds=900):
        """Record that a visit was exposed from begin_utc (ISO, UTC) for some seconds"""
        from astropy.time import Time, TimeDelta
        from lsst.daf.butler import Timespan

        begin = Time(begin_utc, scale="utc")
        timespan = Timespan(begin, begin + TimeDelta(seconds, format="sec"))
        self.records.append(SimpleNamespace(id=visit, timespan=timespan))

    def queryDimensionRecords(self, element, **kwargs):
        # Ignores the query and returns every visit, so the tests check the
        # caller's own date filter.
        assert element == "visit"
        return list(self.records)

    def butler(self, datastore, **kwargs):
        if not self.reachable:
            raise ConnectionError("registry cannot be reached")
        return FakeButler(self)


class FakeButler:
    """Butler that counts itself open until it is closed"""

    def __init__(self, registry):
        self.registry = registry
        registry.open_butlers += 1

    def close(self):
        self.registry.open_butlers -= 1

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()


@pytest.fixture
def registry(monkeypatch):
    """Fake registry behind every Butler that quicklook_core builds directly"""
    import quicklook_core

    fake = FakeRegistry()
    monkeypatch.setattr(quicklook_core, "Butler", fake.butler)
    return fake
