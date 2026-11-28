"""Write backend/constraints.txt: the exact versions, on this computer, of the packages the planner needs.

    python scripts/lock_versions.py        # from the project folder, after the tests have passed

It starts from backend/requirements.txt and follows what each installed package itself needs, so packages
installed here for other work are left out. GitHub's checks and the Docker image install these versions:
    pip install -r requirements.txt -c constraints.txt
A version listed for a package that is not installed there (such as a Windows-only one) has no effect. A package
needed only on another system is not listed, so pip chooses its version. Run it again after changing packages.
"""
from __future__ import annotations

import platform
import sys
from importlib import metadata
from pathlib import Path
from typing import Callable

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def read_requirements(path: Path) -> list[Requirement]:
    lines = (line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [Requirement(line) for line in lines if line]


def _needed(requirement: Requirement, extras: frozenset) -> bool:
    return requirement.marker is None or any(requirement.marker.evaluate({"extra": e}) for e in extras or {""})


def resolve(direct: list[Requirement], version: Callable[[str], str] = metadata.version,
            requires: Callable[[str], list | None] = metadata.requires) -> tuple[dict, list[str]]:
    """(package name -> installed version, problems) for ``direct`` and everything they need on this computer."""
    pins: dict = {}
    problems: list[str] = []
    done: set = set()
    waiting = [(r, "requirements.txt") for r in direct if _needed(r, frozenset())]
    while waiting:
        requirement, asked_by = waiting.pop(0)
        name = canonicalize_name(requirement.name)
        try:
            installed = version(name)
        except metadata.PackageNotFoundError:
            problems.append(f"{name} (needed by {asked_by}) is not installed")
            continue
        if requirement.specifier and not requirement.specifier.contains(installed, prereleases=True):
            problems.append(f"{name} {installed} does not fit '{requirement.specifier}' asked by {asked_by}")
        pins[name] = installed
        extras = frozenset(requirement.extras)
        if (name, extras) in done:
            continue
        done.add((name, extras))
        for text in requires(name) or []:
            child = Requirement(text)
            if _needed(child, extras):
                waiting.append((child, name))
    return pins, sorted(set(problems))


def render(pins: dict) -> str:
    head = ["# Exact versions the tests passed with. Written by scripts/lock_versions.py; do not edit by hand.",
            f"# From Python {platform.python_version()} on {platform.system()}."]
    return "\n".join(head + [f"{name}=={pins[name]}" for name in sorted(pins)]) + "\n"


def main() -> int:
    pins, problems = resolve(read_requirements(BACKEND / "requirements.txt"))
    for problem in problems:
        print("PROBLEM:", problem)
    if problems:
        print("Nothing was written.")
        return 1
    (BACKEND / "constraints.txt").write_text(render(pins), encoding="utf-8", newline="\n")
    print(f"Wrote {len(pins)} versions to {BACKEND / 'constraints.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
