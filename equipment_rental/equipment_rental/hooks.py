app_name = "equipment_rental"
app_title = "Equipment Rental"
app_publisher = "Monart"
app_description = "Equipment Rental and Event Logistics"
app_email = "admin@example.com"
app_license = "MIT"
after_install = ["equipment_rental.setup.install.after_install", "equipment_rental.demo.create_demo_data"]
fixtures = [{
    "dt": "Custom Field",
    "filters": [["name", "in", [
        "Vehicle-vehicle_category",
        "Vehicle-required_driver_clearance",
        "Vehicle-hourly_operating_cost",
        "Vehicle-maintenance_hold",
        "Purchase Order-event_code",
        "Employee-driver_clearance_status",
        "Quotation-transport_mode",
        "Sales Order-transport_mode",
        "Rental Reservation-transport_mode",
        "Rental Reservation-assigned_vehicle",
        "Rental Reservation-assigned_driver",
        "Rental Reservation-allocated_transport_cost",
        "Rental Reservation-include_site_install",
        "Item-is_subhire_only",
        "Item-requires_install",
        "Item-install_mins",
        "Item-recovery_mins",
    ]]],
}]
doc_events = {
    "Item": {"on_update": "equipment_rental.events.item.sync_rental_item_prices"},
    "Sales Order": {"validate": ["equipment_rental.events.sales.apply_rental_pricing_and_crew", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"], "on_submit": "equipment_rental.commercial_sync.on_sales_order_submit", "on_cancel": "equipment_rental.commercial_sync.on_sales_order_cancel"},
    "Quotation": {"validate": ["equipment_rental.events.sales.apply_rental_pricing_and_crew", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"], "on_submit": "equipment_rental.events.sales.upsert_rental_reservation", "on_cancel": "equipment_rental.events.sales.cancel_rental_reservation"},
    "Rental Reservation": {
        "validate": ["equipment_rental.shortage_guard.validate_shortage_and_custody", "equipment_rental.shortage_guard.enforce_minimum_crew_size", "equipment_rental.transport_costing.validate_reservation_transport", "equipment_rental.bond_accounting.sync_bond_and_risk_flags"],
        "before_save": "equipment_rental.commercial_sync.enforce_so_lock_and_push_status",
        "before_update_after_submit": ["equipment_rental.shortage_guard.validate_shortage_and_custody", "equipment_rental.shortage_guard.enforce_minimum_crew_size", "equipment_rental.transport_costing.validate_reservation_transport", "equipment_rental.commercial_sync.enforce_so_lock_and_push_status"],
        "on_submit": "equipment_rental.project_tasks.ensure_rental_project_and_tasks",
        "on_update_after_submit": ["equipment_rental.shortage_guard.validate_shortage_and_custody", "equipment_rental.project_tasks.ensure_rental_project_and_tasks"]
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



add_to_apps_screen = [{"name": "equipment_rental", "logo": "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCIgZmlsbD0ibm9uZSI+PHJlY3Qgd2lkdGg9IjY0IiBoZWlnaHQ9IjY0IiByeD0iMTYiIGZpbGw9IiMwRDk0ODgiLz48cGF0aCBkPSJNMTggMjRoMjhsLTMgMjJIMjFsLTMtMjJ6IiBzdHJva2U9IiNGRkZGRkYiIHN0cm9rZS13aWR0aD0iMyIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPjxwYXRoIGQ9Ik0yNSAyNHYtNGE3IDcgMCAwIDEgMTQgMHY0IiBzdHJva2U9IiNGRkZGRkYiIHN0cm9rZS13aWR0aD0iMyIgc3Ryb2tlLWxpbmVjYXA9InJvdW5kIi8+PHBhdGggZD0iTTI2IDM1bDQgNCA4LTgiIHN0cm9rZT0iI0ZERTA0NyIgc3Ryb2tlLXdpZHRoPSIzIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4=", "title": "Equipment Rental", "route": "/desk/rental-reservation"}]


app_logo_url = "/assets/equipment_rental/images/rental-icon.svg"


doc_events.setdefault("Task", {}).setdefault("on_update", []).append("equipment_rental.project_tasks.sync_task_to_rental_reservation")
doc_events.setdefault("Rental Reservation", {}).setdefault("before_validate", []).append("equipment_rental.rental_hooks.default_include_site_install")
doc_events.setdefault("Rental Reservation", {}).setdefault("before_validate", []).append("equipment_rental.project_tasks.expand_project_dates_for_rental")

# 3WAY_SYNC_START
for dt, evs, fn in [
    ("Sales Order", ("on_update", "on_update_after_submit"), "on_so_update"),
    ("Rental Reservation", ("before_save", "before_update_after_submit", "on_update", "on_update_after_submit"), "on_rr_update"),
    ("Task", ("on_update",), "on_task_update"),
]:
    for ev_name in evs:
        ev = doc_events.setdefault(dt, {}).setdefault(ev_name, [])
        h = f"equipment_rental.equipment_rental.sync_3way.{fn}"
        if isinstance(ev, list) and h not in ev:
            ev.insert(0, h) if ev_name.startswith("before_") else ev.append(h)
# 3WAY_SYNC_END
