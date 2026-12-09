import subprocess

import pytest

from graveyard.gate import check_gate, newest_prereg_tag


def test_newest_tag_uses_version_order():
    assert newest_prereg_tag(["prereg-v1", "prereg-v2.10", "prereg-v2.2", "other"]) == "prereg-v2.10"
    assert newest_prereg_tag(["x"]) is None


def _repo(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    return git


def test_gate_requires_v22_and_head_containing_it(tmp_path):
    git = _repo(tmp_path)
    (tmp_path / "a").write_text("1")
    git("add", "a"); git("commit", "-qm", "c1"); git("tag", "prereg-v2.1")
    with pytest.raises(SystemExit, match="v2.2 or later"):
        check_gate(tmp_path)
    git("checkout", "-qb", "side"); (tmp_path / "b").write_text("2")
    git("add", "b"); git("commit", "-qm", "c2"); git("tag", "prereg-v2.2")
    git("checkout", "-q", "-")                       # back on the branch without the v2.2 commit
    with pytest.raises(SystemExit, match="does not contain"):
        check_gate(tmp_path)
    git("merge", "-q", "side")
    assert check_gate(tmp_path) == "prereg-v2.2"
