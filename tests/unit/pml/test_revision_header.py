import subprocess
from datetime import date
from subprocess import TimeoutExpired

import pytest

from pml import revision_header


def test_explicit_revision_in_header_matches_provenance():
    stamp = date(2026, 5, 4)
    header = revision_header.format_pml_header("abc1234", stamp)
    assert header.splitlines() == ["# mill_ui: abc1234", "# generated: 2026-05-04"]
    assert revision_header.build_provenance("abc1234") == {"mill_ui": "abc1234"}


@pytest.mark.parametrize("error", [FileNotFoundError(), TimeoutExpired("git", 5)], ids=["missing", "timeout"])
def test_unavailable_git_keeps_provenance_explicit(monkeypatch, error):
    def unavailable(*args, **kwargs):
        raise error

    monkeypatch.setattr(subprocess, "run", unavailable)
    assert revision_header.build_provenance() == {"mill_ui": "unknown"}
    assert revision_header.format_pml_header().startswith("# mill_ui: unknown\n")
