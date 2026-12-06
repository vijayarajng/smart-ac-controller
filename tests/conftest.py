"""Fixtures for Smart AC Controller tests."""

from pathlib import Path

import custom_components
import pytest

# The Home Assistant test plugin ships its own `custom_components` package.
# Add this repository's folder so the integration under test is discoverable.
_REPO_COMPONENTS = str(Path(__file__).parent.parent / "custom_components")
if _REPO_COMPONENTS not in custom_components.__path__:
    custom_components.__path__.append(_REPO_COMPONENTS)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load the integration from custom_components/."""
    yield
