import frappe
from equipment_rental.engine.availability import get_available_qty as _get_available_qty

@frappe.whitelist()
def get_available_qty(item_code, start_dt, end_dt):
    return _get_available_qty(item_code, start_dt, end_dt)
