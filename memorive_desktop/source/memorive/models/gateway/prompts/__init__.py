"""Versioned prompts and their registry. The package takes precedence over the sibling prompts.py
module, so its registry is re-exported here unchanged.
"""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys


_REGISTRY_PATH = Path(__file__).resolve().parent.parent / "prompts.py"
_MODULE_NAME = "memorive.models.gateway._core_prompt_registry"
_SPEC = spec_from_file_location(_MODULE_NAME, _REGISTRY_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"cannot load Core prompt registry: {_REGISTRY_PATH}")
_MODULE = module_from_spec(_SPEC)
sys.modules[_MODULE_NAME] = _MODULE
_SPEC.loader.exec_module(_MODULE)

PromptRegistry = _MODULE.PromptRegistry
PromptTemplate = _MODULE.PromptTemplate

# The prompt files lie in this package's folder; code elsewhere reads them from here.
PROMPT_DIR = Path(__file__).parent

__all__ = ["PROMPT_DIR", "PromptRegistry", "PromptTemplate"]
