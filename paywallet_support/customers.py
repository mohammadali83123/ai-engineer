"""Load mock account data and enforce the safe/restricted split at the boundary.

The split is a property of the data (customers.json labels it), so I honour that
label rather than re-deriving it. The Customer type keeps `restricted` separate
from `safe` so that nothing downstream can hand a restricted field to the
composer by accident — you have to ask for it explicitly, and the safety layer
watches for that.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import Customer

DEFAULT_CUSTOMERS = Path(__file__).resolve().parent.parent / "materials" / "customers.json"


class CustomerStore:
    def __init__(self, customers: dict[str, Customer]):
        self._customers = customers

    @classmethod
    def load(cls, path: Path | str = DEFAULT_CUSTOMERS) -> "CustomerStore":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        customers: dict[str, Customer] = {}
        for entry in raw.get("customers", []):
            customers[entry["id"]] = Customer(
                id=entry["id"],
                safe=entry.get("safe", {}),
                restricted=entry.get("restricted", {}),
            )
        return cls(customers)

    def get(self, customer_id: str) -> Customer | None:
        return self._customers.get(customer_id)

    def __contains__(self, customer_id: str) -> bool:
        return customer_id in self._customers
