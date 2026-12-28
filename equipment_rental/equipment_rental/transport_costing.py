import frappe
from frappe.utils import flt, get_datetime, now_datetime, add_days

BASE_MODES = ["Own Fleet", "Tail-Lift Fleet", "Customer Pickup"]

@frappe.whitelist()
def get_available_transport_modes(load_out=None, show_end=None):
    opts = list(BASE_MODES)
    lo, se = (get_datetime(load_out) if load_out else None), (get_datetime(show_end) if show_end else None)
    for r in frappe.get_all("Rental Hired Vehicle", fields=["vehicle_label","available_from","available_to","always_available"], order_by="idx asc"):
        if int(r.always_available or 0) or not lo or (r.available_from and r.available_to and get_datetime(r.available_from)<=lo and get_datetime(r.available_to)>=se):
            if r.vehicle_label not in opts: opts.append(r.vehicle_label)
    if "Hired Truck TBD" not in opts: opts.append("Hired Truck TBD")
    return opts

def get_transport_pill_info(res_doc):
    mode = getattr(res_doc, "transport_mode", None) or "Own Fleet"
    days = int(frappe.db.get_single_value("Rental Settings", "transport_alert_days") or 7)
    lo = get_datetime(res_doc.load_out_datetime) if getattr(res_doc, "load_out_datetime", None) else None
    urgent = bool(lo and lo <= add_days(now_datetime(), days))
    if mode == "Hired Truck TBD": return {"label": "Hired Truck TBD - Book Now" if urgent else "Hired Truck TBD", "is_red": urgent}
    hv = frappe.db.get_value("Rental Hired Vehicle", {"vehicle_label": mode}, "short_pill")
    if hv: return {"label": hv, "is_red": False}
    veh = getattr(res_doc, "assigned_vehicle", None)
    return {"label": f"{mode} ({veh})" if veh else mode, "is_red": False}

def validate_reservation_transport(doc, method=None):
    mode, veh, drv = (getattr(doc,"transport_mode",None) or "Own Fleet"), getattr(doc,"assigned_vehicle",None), getattr(doc,"assigned_driver",None)
    if veh and int(frappe.db.get_value("Vehicle", veh, "maintenance_hold") or 0): frappe.throw(f"Vehicle {veh} is on Maintenance Hold.")
    if veh and drv and (frappe.db.get_value("Employee", drv, "driver_clearance_status") or "") in ("Pending Medical Clearance","Not Authorized to Drive"): frappe.throw(f"Driver {drv} is not cleared to drive.")
    if getattr(doc, "status", "") == "Dispatched":
        if mode == "Hired Truck TBD": frappe.throw("Cannot dispatch while Transport Mode is 'Hired Truck TBD'.")
        hv = frappe.db.get_value("Rental Hired Vehicle", {"vehicle_label": mode}, ["purchase_order","available_from","available_to","always_available"], as_dict=True)
        if hv and not int(hv.always_available or 0):
            if hv.available_from and doc.load_out_datetime and get_datetime(doc.load_out_datetime) < get_datetime(hv.available_from): frappe.throw(f"'{mode}' not available until {hv.available_from}.")
            if hv.available_to and doc.show_end_datetime and get_datetime(doc.show_end_datetime) > get_datetime(hv.available_to): frappe.throw(f"'{mode}' hire ends at {hv.available_to}.")
            po_ok = hv.purchase_order and frappe.db.get_value("Purchase Order", hv.purchase_order, "docstatus") == 1
            ev_po = getattr(doc, "event_code", None) and frappe.db.exists("Purchase Order", {"event_code": doc.event_code, "docstatus": 1})
            if not po_ok and not ev_po: frappe.throw(f"A submitted Purchase Order is required before dispatching '{mode}'.")

@frappe.whitelist()
def allocate_event_transport_costs(event_code, extra_hired_truck_cost=0):
    res_list = frappe.get_all("Rental Reservation", filters={"event_code": event_code, "docstatus": ["<", 2]}, fields=["name","sales_order","project","delivery_round_trip_hrs","pickup_round_trip_hrs","assigned_vehicle","transport_mode"])
    if not res_list: return {"status": "empty"}
    rev_map = {r.name: max(flt(frappe.db.get_value("Sales Order", r.sales_order, "net_total")) if r.sales_order else 0.0, 1.0) for r in res_list}
    total_rev = sum(rev_map.values())
    po_names = set(frappe.get_all("Purchase Order", filters={"event_code": event_code, "docstatus": 1}, pluck="name"))
    for po in frappe.get_all("Rental Hired Vehicle", filters={"vehicle_label": ["in", [r.transport_mode for r in res_list if r.transport_mode]]}, pluck="purchase_order"):
        if po: po_names.add(po)
    pooled_po = sum(flt(frappe.db.get_value("Purchase Order", p, "net_total")) for p in po_names) + flt(extra_hired_truck_cost)
    dr = flt(frappe.db.get_single_value("Rental Settings", "default_fleet_hourly_cost")) or 35.0
    pooled_fleet = sum((flt(r.delivery_round_trip_hrs)+flt(r.pickup_round_trip_hrs))*(flt(frappe.db.get_value("Vehicle", r.assigned_vehicle, "hourly_operating_cost")) or dr) for r in res_list if r.assigned_vehicle)
    pooled_lab = sum(flt(frappe.db.sql("SELECT COALESCE(SUM(costing_amount),0) FROM `tabTimesheet Detail` WHERE project=%s AND activity_type='Delivery & Transit' AND docstatus=1",(r.project,))) for r in res_list if r.project)
    pool = round(pooled_po + pooled_fleet + pooled_lab, 2); allocs = list()
    for r in res_list:
        amt = round(pool * (rev_map[r.name] / total_rev), 2)
        frappe.db.set_value("Rental Reservation", r.name, "allocated_transport_cost", amt)
        allocs.append({"reservation": r.name, "allocated_cost": amt})
    frappe.db.commit(); return {"status": "ok", "total_pooled_cost": pool, "allocations": allocs}
