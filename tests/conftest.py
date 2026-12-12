"""Shared test setup (needs pytest-homeassistant-custom-component)."""

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Imported here first, so that Home Assistant's loader finds this folder and not the empty one of the test package.
import custom_components  # noqa: E402,F401
