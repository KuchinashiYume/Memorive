"""The background service the window talks to. service_main.py (python -m memorive.desktop.service)
builds the controllers, review service and application facade (facade.py) and serves them over IPC
(protocol.py, client.py, ipc_auth.py authenticates the loopback). Also control_store.py (window
state), single_instance.py (one window per user), locator.py (job and artifact links),
diagnostics.py, support_bundle.py and capability_adapters.py; schemas/ holds the facade's contract
schemas.
"""

from memorive.desktop.service.adapters import RealFacadeAdapter, REQUIRED_FACADE_METHODS
from memorive.desktop.service.client import ApplicationServiceClient
from memorive.desktop.service.control_store import ControlStore
from memorive.desktop.service.locator import StableLocator, StableLocatorResolver
from memorive.desktop.service.service import ApplicationServiceHost
from memorive.desktop.service.single_instance import SingleInstanceCoordinator


__all__ = [
    "ApplicationServiceClient",
    "ApplicationServiceHost",
    "ControlStore",
    "REQUIRED_FACADE_METHODS",
    "RealFacadeAdapter",
    "SingleInstanceCoordinator",
    "StableLocator",
    "StableLocatorResolver",
]

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
from memorive.desktop.service.adapters import FakeFacadeAdapter
from memorive.desktop.service.adapters import REQUIRED_FACADE_METHODS
from memorive.desktop.service.watch import EventCursorReconciler
__all__ = [*__all__, 'EventCursorReconciler', 'FakeFacadeAdapter', 'REQUIRED_FACADE_METHODS']
