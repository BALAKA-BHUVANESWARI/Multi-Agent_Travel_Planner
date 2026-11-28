"""The locked versions, GitHub's checks and the Docker image must agree with each other."""
import importlib.util
from importlib import metadata

import pytest
from packaging.utils import canonicalize_name

from app.core import config

ROOT = config.PROJECT_ROOT
spec = importlib.util.spec_from_file_location("lock_versions", ROOT / "scripts" / "lock_versions.py")
lock_versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lock_versions)
parse = lock_versions.Requirement

INSTALLED = {"app-server": "2.0", "helper": "1.4", "windows-only": "3.0", "extra-part": "5.0", "other-work": "9.9"}
NEEDS = {"app-server": ["Helper>=1", 'windows-only; sys_platform == "no-such-system"',
                        'extra_part; extra == "full"'],
         "helper": ["app-server"]}


def fake_version(name):
    if name not in INSTALLED:
        raise metadata.PackageNotFoundError(name)
    return INSTALLED[name]


def resolve(*texts):
    return lock_versions.resolve([parse(t) for t in texts], fake_version, NEEDS.get)


def test_only_what_the_planner_needs_is_listed():
    pins, problems = resolve("app-server>=1")
    assert pins == {"app-server": "2.0", "helper": "1.4"} and problems == []      # not other-work, not another system


def test_an_extra_that_is_asked_for_is_followed():
    assert resolve("app-server[full]")[0]["extra-part"] == "5.0"


def test_a_missing_or_too_old_package_is_a_problem():
    problems = resolve("app-server>=3", "not-there")[1]
    assert any("does not fit" in p for p in problems) and any("not-there" in p for p in problems)


def test_the_written_file_is_sorted_and_exact():
    lines = lock_versions.render({"b": "2", "a": "1"}).splitlines()
    assert lines[-2:] == ["a==1", "b==2"] and all(line.startswith("#") for line in lines[:-2])


def test_every_package_asked_for_has_a_locked_version_that_fits():
    path = ROOT / "backend" / "constraints.txt"
    if not path.is_file():
        pytest.skip("backend/constraints.txt is not written yet: python scripts/lock_versions.py")
    pins = {canonicalize_name(r.name): r for r in lock_versions.read_requirements(path)}
    for wanted in lock_versions.read_requirements(ROOT / "backend" / "requirements.txt"):
        name = canonicalize_name(wanted.name)
        assert name in pins, f"{name} has no locked version: run python scripts/lock_versions.py"
        version = next(iter(pins[name].specifier)).version
        assert wanted.specifier.contains(version, prereleases=True), f"{name} {version} does not fit {wanted}"


def test_github_and_docker_install_the_locked_versions():
    install = "-r requirements.txt -c constraints.txt"
    for path in (ROOT / "backend" / "Dockerfile", ROOT / ".github" / "workflows" / "checks.yml"):
        if not path.is_file():                                      # the Docker image holds neither file
            pytest.skip(f"{path.name} is not here")
        text = path.read_text(encoding="utf-8")
        assert install in text and "npm ci " in text and "npm install" not in text
