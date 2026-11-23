"""Reading a provider's bill from a local JSON or CSV file into settlement observations.

Component API: nothing in the app calls it. The caller names the file and the folder it must lie in
(local_files.py); accounting/reconciliation.py compares the observations with the recorded calls.
"""

from memorive.models.gateway.accounting.adapters.local_files import load_csv_observations, load_json_observations

__all__ = ["load_csv_observations", "load_json_observations"]
