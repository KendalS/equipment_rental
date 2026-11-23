import json, frappe
from equipment_rental.engine.availability import get_available_qty as _get_available_qty
from equipment_rental.engine.custody import acknowledge_instructions as _ack, dispatch_reservation as _dispatch, return_reservation as _ret
from equipment_rental.engine.billing import generate_settlement_invoice as _settle
from equipment_rental.engine.subhire_and_bonds import create_subhire_po as _subhire, create_security_bond_invoice as _bond
from equipment_rental.engine.feedback import submit_customer_feedback as _csat

@frappe.whitelist()
def get_available_qty(item_code, start_dt, end_dt): return _get_available_qty(item_code, start_dt, end_dt)

@frappe.whitelist()
def acknowledge_instructions(reservation_name): return _ack(reservation_name)

@frappe.whitelist()
def dispatch_reservation(reservation_name, client_signed_by=None, client_signature=None, unattended_drop_photo=None, bypass_payment=0): return _dispatch(reservation_name, client_signed_by, client_signature, unattended_drop_photo, bool(int(bypass_payment)))

@frappe.whitelist()
def return_reservation(reservation_name, return_lines): return _ret(reservation_name, json.loads(return_lines) if isinstance(return_lines, str) else return_lines)

@frappe.whitelist()
def generate_settlement_invoice(reservation_name, actual_return_dt=None): return _settle(reservation_name, actual_return_dt)

@frappe.whitelist()
def create_subhire_po(reservation_name, item_code, supplier, qty, rate=0.0, is_special_subhire=0): return _subhire(reservation_name, item_code, supplier, qty, rate, bool(int(is_special_subhire)))

@frappe.whitelist()
def create_security_bond_invoice(reservation_name, hire_subtotal=0.0): return _bond(reservation_name, hire_subtotal)

@frappe.whitelist(allow_guest=True)
def submit_customer_feedback(reservation_name, token, rating, feedback=""): return _csat(reservation_name, token, rating, feedback)
