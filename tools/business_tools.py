"""Compatibility re-exports — implementations live in tools/core/*; catalog is YAML."""

from tools.core.address import parse_bangladesh_address
from tools.core.courier import track_consignment
from tools.core.escalate import escalate_to_human
from tools.core.inventory import calculate_reorder_level
from tools.core.mfs import verify_mfs_payment, verify_mfs_trxid
from tools.core.stock import lookup_product_stock

__all__ = [
    "lookup_product_stock",
    "parse_bangladesh_address",
    "verify_mfs_payment",
    "verify_mfs_trxid",
    "track_consignment",
    "calculate_reorder_level",
    "escalate_to_human",
]
