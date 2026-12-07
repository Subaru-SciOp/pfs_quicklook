import os
from types import SimpleNamespace

import pytest


class FakeRegistry:
    """Visit records and datasets of a repository, served by the fake Butlers it builds

    Attributes
    ----------
    reachable : bool
        If False, building a Butler raises ConnectionError, as a registry
        that cannot be reached does.
    open_butlers : int
        Butlers built and not yet closed
    datasets : dict
        Dataset type name to a function that builds the dataset
    unreadable : dict
        Visit number to the error that every read of that visit raises
    read : list of str
        Dataset type names in the order they were read
    """

    def __init__(self):
        self.records = []
        self.reachable = True
        self.open_butlers = 0
        self.datasets = {}
        self.unreadable = {}
        self.read = []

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

    def butler(self, datastore, collections=(), **kwargs):
        if not self.reachable:
            raise ConnectionError("registry cannot be reached")
        return FakeButler(self, collections)


class FakeButler:
    """Butler that counts itself open until it is closed, and then refuses to read"""

    def __init__(self, registry, collections):
        self.registry = registry
        # The collection of a visit is <base collection>/<visit>.
        self.visit = int(os.path.basename(collections[0])) if collections else None
        self.closed = False
        registry.open_butlers += 1

    def get(self, name, *args, **kwargs):
        self._refuse_if_closed()
        self.registry.read.append(name)
        if self.visit in self.registry.unreadable:
            raise self.registry.unreadable[self.visit]
        return self.registry.datasets[name]()

    def exists(self, name, data_id):
        self._refuse_if_closed()
        return True

    def close(self):
        if not self.closed:
            self.closed = True
            self.registry.open_butlers -= 1

    def _refuse_if_closed(self):
        # The real Butler raises the same error.
        if self.closed:
            raise RuntimeError(
                "Attempted to use a Butler instance which has been closed."
            )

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
