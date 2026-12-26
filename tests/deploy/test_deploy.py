"""scripts/deploy.py in a small repository of its own, with a pretend "docker" that writes down what it is asked."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deploy.py"
# A commit with the file "broken" cannot start.
DOCKER = """#!/bin/sh
echo "$(cat version) $*" >> "$ASKED"
case "$*" in *up*) test ! -e broken ;; esac
"""


class Server:
    def __init__(self, folder: Path) -> None:
        self.origin, self.clone, self.asked = folder / "origin", folder / "clone", folder / "asked"
        programs = folder / "programs"
        programs.mkdir()
        (programs / "docker").write_text(DOCKER)
        (programs / "docker").chmod(0o755)
        who = {f"GIT_{role}_{part}": "x@y.example" for role in ("AUTHOR", "COMMITTER") for part in ("NAME", "EMAIL")}
        self.environment = {**os.environ, **who, "ASKED": str(self.asked), "PATH": f"{programs}:{os.environ['PATH']}"}
        self.origin.mkdir()
        self.git(self.origin, "init", "--quiet", "--initial-branch=main")
        (self.origin / "scripts").mkdir()
        shutil.copy(SCRIPT, self.origin / "scripts")
        self.first = self.commit(version="first")
        self.git(folder, "clone", "--quiet", str(self.origin), str(self.clone))

    def git(self, folder: Path, *arguments: str) -> str:
        done = subprocess.run(
            ["git", *arguments], cwd=folder, env=self.environment, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, **files: str) -> str:
        for name, text in files.items():
            path = self.origin / name.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git(self.origin, "add", "--all")
        self.git(self.origin, "commit", "--quiet", "--message", "change")
        return self.git(self.origin, "rev-parse", "HEAD")

    def deploy(self, wish: str) -> subprocess.CompletedProcess[str]:
        """As sshd does it when the pipeline asks."""
        environment = {**self.environment, "SSH_ORIGINAL_COMMAND": wish}
        script = [sys.executable, str(self.clone / "scripts" / "deploy.py")]
        return subprocess.run(script, env=environment, check=False, capture_output=True, text=True)

    def running(self) -> str:
        return self.git(self.clone, "rev-parse", "HEAD")

    def asked_docker(self) -> list[str]:
        return self.asked.read_text().splitlines() if self.asked.exists() else []


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_one_gateway_changes_after_the_other(server: Server) -> None:
    second = server.commit(version="second")
    assert server.deploy(second).returncode == 0
    assert server.running() == second
    up = "second compose up --detach --wait --quiet-pull"
    assert server.asked_docker()[:4] == [
        "second compose build --quiet",
        f"{up} gateway-1",
        f"{up} gateway-2",
        f"{up} --remove-orphans",
    ]


def test_what_does_not_start_is_taken_back(server: Server) -> None:
    broken = server.commit(version="second", broken="")
    result = server.deploy(broken)
    assert (result.returncode, "is running again" in result.stderr) == (1, True)
    assert server.running() == server.first
    started_again = [line for line in server.asked_docker() if line.startswith("first compose up")]
    assert len(started_again) == 3


def test_an_earlier_commit_can_come_back(server: Server) -> None:
    server.deploy(server.commit(version="second"))
    assert server.deploy(server.first).returncode == 0
    assert server.running() == server.first


def test_only_a_commit_of_the_main_branch(server: Server) -> None:
    server.git(server.origin, "checkout", "--quiet", "-b", "somewhere-else")
    elsewhere = server.commit(version="elsewhere")
    for wish in (elsewhere, "0" * 40, "main", "", f"{server.first}; reboot", "--help"):
        assert server.deploy(wish).returncode == 1, wish
    assert server.running() == server.first
    assert server.asked_docker() == []


def test_changes_by_hand_are_not_lost(server: Server) -> None:
    (server.clone / "version").write_text("changed by hand")
    assert server.deploy(server.commit(version="second")).returncode == 1
    assert (server.clone / "version").read_text() == "changed by hand"


def test_the_proxy_starts_again_only_for_a_new_file_of_its_own(server: Server) -> None:
    server.deploy(server.commit(version="second"))
    assert not any("restart" in line for line in server.asked_docker())
    server.deploy(server.commit(version="third", infra__proxy__Caddyfile="new"))
    assert "third compose restart proxy" in server.asked_docker()
