import shutil
import subprocess
import sys
from pathlib import Path

import pytest

VERSION_PY = Path(__file__).resolve().parents[1] / "version.py"


def git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def reported_version(repo):
    out = subprocess.run(
        [sys.executable, "version.py"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.strip().removeprefix("PFS QuickLook version: ")


def head(repo):
    return subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    shutil.copy(VERSION_PY, tmp_path)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "version.py")
    git(tmp_path, "commit", "-q", "-m", "first")
    return tmp_path


def modify(repo):
    with (repo / "version.py").open("a") as f:
        f.write("# local edit\n")


def test_a_clean_tagged_commit_is_the_tag(repo):
    git(repo, "tag", "v1.0.0")

    assert reported_version(repo) == "v1.0.0"


def test_a_dirty_tagged_commit_is_marked_dirty(repo):
    git(repo, "tag", "v1.0.0")
    modify(repo)

    assert reported_version(repo) == "v1.0.0-dirty"


def test_a_commit_after_the_tag_has_the_distance_and_the_hash(repo):
    git(repo, "tag", "v1.0.0")
    git(repo, "commit", "-q", "--allow-empty", "-m", "second")

    assert reported_version(repo) == f"v1.0.0-1-g{head(repo)}"


def test_a_repository_without_tags_is_v0_0_0_and_the_hash(repo):
    assert reported_version(repo) == f"v0.0.0-g{head(repo)}"


def test_a_dirty_repository_without_tags_is_marked_dirty(repo):
    modify(repo)

    assert reported_version(repo) == f"v0.0.0-g{head(repo)}-dirty"
