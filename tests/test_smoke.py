"""Smoke tests that ensure the package imports cleanly."""

from __future__ import annotations


def test_package_imports() -> None:
    import chompute

    assert chompute.__version__


def test_subpackages_import() -> None:
    import chompute.api  # noqa: F401
    import chompute.cli  # noqa: F401
    import chompute.mcp  # noqa: F401
    import chompute.node  # noqa: F401
