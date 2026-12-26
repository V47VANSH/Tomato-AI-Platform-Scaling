"""Bring one commit of the main branch to the server that this runs on, and go back if it does not work.

On the server, in the clone that is running:  python3 scripts/deploy.py <commit>

Usually the pipeline does that (.github/workflows/deploy.yml). Its SSH key can start this program and nothing else, and
sshd then hands over the commit in SSH_ORIGINAL_COMMAND. Whoever steals that key can only bring back a commit that was
in the main branch already.
"""

import fcntl
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
COMMIT = re.compile(r"[0-9a-f]{40}")
OLD_IMAGES = "72h"  # until then an earlier commit can be built again quickly


def main():
    wish = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SSH_ORIGINAL_COMMAND", "")
    if not COMMIT.fullmatch(wish):
        sys.exit("Please name one commit, with all its 40 letters and digits.")
    with (REPOSITORY / ".git" / "deploy.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # two at once would build and start against each other
        deploy(wish)


def deploy(commit):
    check_may_deploy(commit)
    before = ask_git("rev-parse", "HEAD")
    try:
        start(commit)
    except subprocess.CalledProcessError as error:
        print(f"FAILED {' '.join(error.cmd)}", flush=True)
        if before == commit:
            sys.exit("This commit was running before, so there is nothing to go back to.")
        start(before)
        sys.exit(f"{commit[:7]} did not start. {before[:7]} is running again.")
    run("docker", "image", "prune", "--force", "--filter", f"until={OLD_IMAGES}")
    print(f"ok     {commit[:7]} is running")


def check_may_deploy(commit):
    run("git", "fetch", "--quiet", "origin", "main")
    if commit not in ask_git("rev-list", "FETCH_HEAD").split():
        sys.exit("This commit is not in the main branch.")
    if ask_git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("Somebody changed files on the server by hand. Please bring those changes into the repository first.")


def start(commit):
    """The old containers answer until the new images are built. Then one gateway stays while the other one changes."""
    began = time.monotonic()
    proxy_changes = ask_git("diff", "--name-only", "HEAD", commit, "--", "infra/proxy")
    run("git", "checkout", "--quiet", "--detach", commit)
    run("docker", "compose", "build", "--quiet")
    for gateway in ("gateway-1", "gateway-2"):  # with everything that it needs, such as the tables
        run("docker", "compose", "up", "--detach", "--wait", "--quiet-pull", gateway)
    run("docker", "compose", "up", "--detach", "--wait", "--quiet-pull", "--remove-orphans")
    if proxy_changes:  # Compose does not notice another text in a file that it has given to a container
        run("docker", "compose", "restart", "proxy")
    print(f"       {commit[:7]} started in {time.monotonic() - began:.0f} s", flush=True)


def run(*command):
    subprocess.run(command, cwd=REPOSITORY, check=True)


def ask_git(*arguments):
    command = ["git", *arguments]
    result = subprocess.run(command, cwd=REPOSITORY, check=True, stdout=subprocess.PIPE, text=True)
    return result.stdout.strip()


if __name__ == "__main__":
    main()
