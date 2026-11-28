"""The accounting panel: model costs by profile over 7 or 30 days or this month, in the user's currency,
reached by accounting.* and models.get_commerce_context_v1 (product_controller.py). projection.py
builds it from recorded call attempts, commerce_context.py the price context. Read only.
"""

from memorive.desktop.accounting.product_controller import ACCOUNTING_METHODS, AccountingProductController

__all__ = ["ACCOUNTING_METHODS", "AccountingProductController"]
