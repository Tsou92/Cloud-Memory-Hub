"""ADR-0082: real Git worktree routing without a local path becoming identity."""

import shutil
import subprocess

import pytest
from cloud_memory_hub.repository_identity import (
    RepositoryIdentityUnavailable,
    repository_fingerprint,
    workspace_fingerprint,
)


def git(directory, *arguments):
    subprocess.run(
        ["git", "-C", str(directory), *arguments],
        check=True,
        capture_output=True,
        timeout=15,
    )


def test_hosted_git_transports_and_unrelated_remotes():
    identity = repository_fingerprint("https://github.com/SyntheticOrg/Sample.git")
    assert identity == repository_fingerprint("git@github.com:syntheticorg/sample.git")
    assert identity == repository_fingerprint("ssh://git@github.com:22/syntheticorg/sample")
    assert identity == repository_fingerprint("https://synthetic@github.com/SyntheticOrg/Sample")
    assert identity != repository_fingerprint("https://github.com/OtherOrg/Sample.git")
    assert identity != repository_fingerprint("ssh://git@github.com:2022/SyntheticOrg/Sample")
    assert repository_fingerprint("git@example.test:Sample") != repository_fingerprint(
        "git@example.test:/Sample"
    )
    assert repository_fingerprint("/tmp/synthetic-repo") is None
    assert repository_fingerprint("C:/synthetic-repo") is None


@pytest.mark.skipif(not shutil.which("git"), reason="real Git worktree test")
def test_worktree_in_an_unrelated_directory_uses_common_repository_config(tmp_path, monkeypatch):
    main = tmp_path / "project"
    other = tmp_path / "unrelated" / "nested"
    main.mkdir()
    other.mkdir(parents=True)
    git(main, "init", "-b", "main")
    git(main, "remote", "add", "origin", "git@github.com:syntheticorg/sample.git")
    git(
        main,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.test",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-m",
        "synthetic",
    )
    worktree = other / "temporary"
    git(main, "worktree", "add", "-b", "temporary", str(worktree))
    child = worktree / "nested"
    child.mkdir()
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "invalid"))
    key = repository_fingerprint("https://github.com/syntheticorg/sample")
    assert workspace_fingerprint(child) == workspace_fingerprint(main) == key
    assert workspace_fingerprint(other) is None
    assert workspace_fingerprint(None) is None


def test_timed_out_git_does_not_treat_a_worktree_as_a_personal_directory(tmp_path, monkeypatch):
    worktree = tmp_path / "linked"
    subdirectory = worktree / "src"
    subdirectory.mkdir(parents=True)
    (worktree / ".git").write_text("gitdir: synthetic linked metadata\n")

    def slow_git(command, *, timeout, **kwargs):
        raise subprocess.TimeoutExpired(command[0], timeout)

    monkeypatch.setattr(subprocess, "run", slow_git)
    assert workspace_fingerprint(tmp_path, require_resolved=True) is None
    assert workspace_fingerprint(subdirectory) is None
    with pytest.raises(RepositoryIdentityUnavailable, match="repository_identity_unavailable"):
        workspace_fingerprint(subdirectory, require_resolved=True)
