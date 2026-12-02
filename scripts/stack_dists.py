"""List or prune the Python distributions that the LSST stack already provides.

Usage (with the stack's python, and without the userlib on PYTHONPATH):
    python stack_dists.py constraints     # print pip constraints pinning every stack distribution
    python stack_dists.py prune DIR       # delete from a `pip --target DIR` every stack distribution
"""

import csv
import re
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

from packaging.version import InvalidVersion, Version


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def stack_versions(exclude: Path | None = None) -> dict[str, str]:
    """Map each importable distribution to its version, skipping any installed under `exclude`."""
    found: dict[str, str] = {}
    for dist in distributions():
        name = dist.metadata["Name"]
        location = Path(dist.locate_file("")).resolve()
        if not name or (exclude and location.is_relative_to(exclude)):
            continue
        found.setdefault(normalize(name), dist.version)
    return found


def print_constraints() -> None:
    for name, version in sorted(stack_versions().items()):
        try:
            Version(version)
        except InvalidVersion:
            continue  # eups-built LSST packages: not on PyPI, so pip never resolves them
        print(f"{name}=={version}")


def prune(target: Path) -> None:
    stack = stack_versions(exclude=target)
    kept = []
    for info in sorted(target.glob("*.dist-info")):
        name = normalize(info.name.removesuffix(".dist-info").rsplit("-", 1)[0])
        if name not in stack:
            kept.append(info.name.removesuffix(".dist-info"))
            continue
        with (info / "RECORD").open() as record:
            for row in csv.reader(record):
                # pip --target records bin/, etc/ and share/ files as ../../<dir>/...
                path = (target / row[0].removeprefix("../../")).resolve()
                if path.is_relative_to(target) and path.is_file():
                    path.unlink()
        shutil.rmtree(info)
    for path in sorted(target.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    print(f"Kept {len(kept)} distributions not provided by the stack: {' '.join(kept)}")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["constraints"]:
            print_constraints()
        case ["prune", target]:
            prune(Path(target).resolve())
        case _:
            sys.exit(__doc__)
