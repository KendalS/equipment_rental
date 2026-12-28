app_name = "equipment_rental"
app_title = "Equipment Rental"
app_publisher = "Monart"
app_description = "Equipment Rental and Event Logistics"
app_email = "admin@example.com"
app_license = "gpl-3.0"
after_install = "equipment_rental.setup.install.after_install"
doc_events = {
    "Item": {"on_update": "equipment_rental.events.item.sync_rental_item_prices"},
    "Sales Order": {"validate": ["equipment_rental.events.sales.apply_rental_pricing_and_crew", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"], "on_submit": "equipment_rental.commercial_sync.on_sales_order_submit", "on_cancel": "equipment_rental.commercial_sync.on_sales_order_cancel"},
    "Quotation": {"validate": ["equipment_rental.events.sales.apply_rental_pricing_and_crew", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"], "on_submit": "equipment_rental.events.sales.upsert_rental_reservation", "on_cancel": "equipment_rental.events.sales.cancel_rental_reservation"},
    "Rental Reservation": {
        "validate": ["equipment_rental.shortage_guard.validate_shortage_and_custody", "equipment_rental.shortage_guard.enforce_minimum_crew_size", "equipment_rental.transport_costing.validate_reservation_transport", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"],
        "before_save": "equipment_rental.commercial_sync.enforce_so_lock_and_push_status",
        "before_update_after_submit": ["equipment_rental.shortage_guard.validate_shortage_and_custody", "equipment_rental.shortage_guard.enforce_minimum_crew_size", "equipment_rental.transport_costing.validate_reservation_transport", "equipment_rental.commercial_sync.enforce_so_lock_and_push_status"],
        "on_submit": ["equipment_rental.rental_hooks.ensure_reservation_tasks", "equipment_rental.project_tasks.ensure_rental_project_and_tasks"],
        "on_update_after_submit": "equipment_rental.shortage_guard.validate_shortage_and_custody"
    },
    "Stock Entry": {"validate": "equipment_rental.shortage_guard.guard_fleet_outbound_transfer"},
    "Timesheet": {"on_submit": "equipment_rental.rental_hooks.on_timesheet_submit"},
    "Task": {"on_update": ["equipment_rental.rental_hooks.on_task_update", "equipment_rental.project_tasks.on_task_status_change"]}
}
scheduler_events = {"hourly": ["equipment_rental.reminders.send_24h_return_reminders"]}


try:
    doc_events
except NameError:
    doc_events = {}
doc_events.setdefault("Project", {})
_existing_proj_hook = doc_events["Project"].get("on_update")
_new_proj_hook = "equipment_rental.equipment_rental.doctype.rental_reservation.rental_reservation.sync_project_dates_everywhere"
if isinstance(_existing_proj_hook, list):
    if _new_proj_hook not in _existing_proj_hook:
        _existing_proj_hook.append(_new_proj_hook)
elif isinstance(_existing_proj_hook, str):
    if _existing_proj_hook != _new_proj_hook:
        doc_events["Project"]["on_update"] = [_existing_proj_hook, _new_proj_hook]
else:
    doc_events["Project"]["on_update"] = _new_proj_hook
