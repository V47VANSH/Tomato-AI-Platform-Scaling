"""Look for known security holes in the images that a server runs.

The images have to exist:  docker compose build && python scripts/scan_images.py

A hole counts only if it is serious and an update exists that closes it. In an image of our own we then have to do
something, so the program fails. The images of others are only reported: their makers have to build them again, and what
we can do is to look for a newer version.
"""

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
# With its fingerprint, so that nobody can put another program behind this name.
SCANNER = "anchore/grype:v0.124.0@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77"
SERIOUS = {"High", "Critical"}
OURS = "tomato/"
AT_ONCE = 3  # each one needs about 500 MB of memory
ONLY_FOR_TESTS = {"tomato/mock-login", "tomato/mock-provider"}


def main():
    images = sorted(read_images() - ONLY_FOR_TESTS)
    with tempfile.TemporaryDirectory() as folder:  # for the list of known holes, which is loaded once
        run_scanner(folder, "db", "update")
        with ThreadPoolExecutor(AT_ONCE) as pool:
            results = pool.map(lambda image: find_holes(folder, image), images)
            has_to_be_repaired = [report(image, holes) for image, holes in zip(images, results, strict=True)]
        run_scanner(folder, "db", "delete")  # its files belong to another user, so we could not remove them
    if any(has_to_be_repaired):
        print("Use a newer base image, or a newer version of the package. Then build again.")
        sys.exit(1)


def read_images():
    command = ["docker", "compose", "--env-file", ".env.example", "config", "--images"]
    result = subprocess.run(command, cwd=REPOSITORY, check=True, stdout=subprocess.PIPE, text=True)
    return set(result.stdout.split())


def find_holes(folder, image):
    """Return one line for each hole."""
    found = json.loads(run_scanner(folder, image, "--only-fixed", "--output", "json"))["matches"]
    return sorted({describe(match) for match in found if match["vulnerability"]["severity"] in SERIOUS})


def describe(match):
    package, hole = match["artifact"], match["vulnerability"]
    fixed_in = ", ".join(hole["fix"]["versions"])
    return f"{hole['severity']}: {package['name']} {package['version']}, fixed in {fixed_in} ({hole['id']})"


def run_scanner(folder, *arguments):
    docker = ["docker", "run", "--rm", "--volume", "/var/run/docker.sock:/var/run/docker.sock"]
    settings = ["--volume", f"{folder}:/holes", "--env", "GRYPE_DB_CACHE_DIR=/holes"]
    settings += ["--env", "GRYPE_DB_AUTO_UPDATE=false", "--env", "GRYPE_CHECK_FOR_APP_UPDATE=false"]
    command = [*docker, *settings, SCANNER, *arguments]
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout


def report(image, holes):
    """Return whether we have to do something."""
    is_ours = image.startswith(OURS)
    if not holes:
        print("ok    ", image)
    elif is_ours:
        print("WRONG ", image, *holes, sep="\n        ")
    else:
        print("note  ", image, f"has {len(holes)}. Is there a newer version?")
    return is_ours and bool(holes)


if __name__ == "__main__":
    main()
