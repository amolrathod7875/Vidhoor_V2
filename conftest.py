"""Limit repository pytest discovery and install isolation before collection."""

from pathlib import Path

from backend.tests import offline_guard

offline_guard.install()

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    tests = offline_guard.ROOT / "backend" / "tests"
    for arg in config.args:
        path = (Path.cwd() / arg.split("::", 1)[0]).resolve()
        if path not in tests.parents and not path.is_relative_to(tests):
            raise pytest.UsageError("Offline pytest accepts only backend/tests targets")
    config.option.basetemp = str(offline_guard.scratch_root() / "pytest")
    config.option.log_file = str(offline_guard.scratch_root() / "pytest.log")
    offline_guard.block_native_clients()


def pytest_ignore_collect(collection_path, config):
    tests = offline_guard.ROOT / "backend" / "tests"
    if collection_path.is_relative_to(tests / "test_logs"):
        return True
    if collection_path not in tests.parents and not collection_path.is_relative_to(tests):
        return True
    return None


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    excluded = [item for item in items if item.get_closest_marker("network") or item.get_closest_marker("integration")]
    if excluded:
        config.hook.pytest_deselected(items=excluded)
        items[:] = [item for item in items if item not in excluded]


def pytest_sessionfinish(session, exitstatus):
    if offline_guard.violations() and exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter):
    if offline_guard.violations():
        terminalreporter.write_line("Offline guard blocked: " + ", ".join(offline_guard.violations()))
