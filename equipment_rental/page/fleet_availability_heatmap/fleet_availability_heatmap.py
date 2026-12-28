import frappe
from frappe.utils import getdate, add_days, get_datetime, flt
from datetime import datetime, time, timedelta

@frappe.whitelist()
def get_heatmap_data(start_date=None, days=14, search=None, booked_only=0):
    start = getdate(start_date) if start_date else getdate()
    days = int(days or 14)
    booked_only = int(booked_only or 0)
    dates = [add_days(start, i) for i in range(days)]
    end_date = dates[-1]

    settings = frappe.get_single("Rental Settings")
    avail_wh = settings.get("default_rental_warehouse")
    on_hire_wh = settings.get("on_hire_warehouse")
    quarantine_wh = settings.get("quarantine_warehouse")
    turnaround_hrs = flt(settings.get("default_turnaround_hours") or 0)
    rental_warehouses = [w for w in [avail_wh, on_hire_wh, quarantine_wh] if w]

    item_codes = set()
    if frappe.db.exists("Item Group", "2000 - Stanmart Rental Equipment"):
        ig = frappe.db.get_value("Item Group", "2000 - Stanmart Rental Equipment", ["lft", "rgt"], as_dict=True)
        if ig:
            groups = frappe.get_all("Item Group", filters={"lft": [">=", ig.lft], "rgt": ["<=", ig.rgt]}, pluck="name")
            item_codes.update(frappe.get_all("Item", filters={"item_group": ["in", groups], "disabled": 0}, pluck="name"))
    if rental_warehouses:
        item_codes.update(frappe.get_all("Bin", filters={"warehouse": ["in", rental_warehouses]}, pluck="item_code"))
    item_codes.update(frappe.db.sql("SELECT DISTINCT rri.item_code FROM `tabRental Reservation Item` rri INNER JOIN `tabRental Reservation` rr ON rr.name = rri.parent WHERE rr.docstatus < 2", pluck=True))

    if not item_codes:
        return {"dates": [str(d) for d in dates], "rows": []}

    items = frappe.get_all("Item", filters={"name": ["in", list(item_codes)], "disabled": 0}, fields=["name", "item_name", "item_group"], order_by="item_group asc, name asc")
    if search:
        q = search.strip().lower()
        items = [it for it in items if q in it.name.lower() or q in (it.item_name or "").lower()]

    stock_map = {}
    if rental_warehouses and items:
        for b in frappe.get_all("Bin", filters={"item_code": ["in", [i.name for i in items]], "warehouse": ["in", rental_warehouses]}, fields=["item_code", "warehouse", "actual_qty"]):
            entry = stock_map.setdefault(b.item_code, {"avail": 0.0, "on_hire": 0.0, "quarantine": 0.0})
            if b.warehouse == avail_wh: entry["avail"] += flt(b.actual_qty)
            elif b.warehouse == on_hire_wh: entry["on_hire"] += flt(b.actual_qty)
            elif b.warehouse == quarantine_wh: entry["quarantine"] += flt(b.actual_qty)

    win_start_dt = datetime.combine(start, time.min)
    win_end_dt = datetime.combine(end_date, time.max)
    reservations = frappe.db.sql("""
        SELECT rr.name, rr.customer, rr.event_code, rr.status, rr.load_out_datetime, rr.show_end_datetime, rr.ready_again_datetime, rri.item_code, rri.qty, rri.returned_qty
        FROM `tabRental Reservation` rr INNER JOIN `tabRental Reservation Item` rri ON rri.parent = rr.name
        WHERE rr.docstatus < 2 AND IFNULL(rr.status, 'Draft') NOT IN ('Cancelled', 'Closed', 'Completed', 'Returned')
          AND rr.load_out_datetime IS NOT NULL AND rr.load_out_datetime <= %s
    """, (win_end_dt,), as_dict=True)

    parsed_res = []
    for r in reservations:
        s_dt = get_datetime(r.load_out_datetime)
        e_dt = get_datetime(r.ready_again_datetime) if r.ready_again_datetime else (get_datetime(r.show_end_datetime) + timedelta(hours=turnaround_hrs) if r.show_end_datetime else s_dt + timedelta(hours=24))
        if e_dt < win_start_dt: continue
        show_end_dt = get_datetime(r.show_end_datetime) if r.show_end_datetime else e_dt
        net_qty = max(0.0, flt(r.qty) - flt(r.returned_qty))
        if net_qty > 0:
            parsed_res.append({"name": r.name, "customer": r.customer, "event_code": r.event_code or "", "status": r.status or "Draft", "item_code": r.item_code, "qty": net_qty, "start_dt": s_dt, "show_end_dt": show_end_dt, "ready_dt": e_dt})

    rows = []
    for it in items:
        st = stock_map.get(it.name, {"avail": 0.0, "on_hire": 0.0, "quarantine": 0.0})
        total_fleet = st["avail"] + st["on_hire"]
        cells, has_booking = [], False
        for d in dates:
            day_start, day_end = datetime.combine(d, time.min), datetime.combine(d, time.max)
            booked_qty, in_turnaround, bookings = 0.0, False, []
            for r in parsed_res:
                if r["item_code"] == it.name and r["start_dt"] <= day_end and r["ready_dt"] >= day_start:
                    booked_qty += r["qty"]
                    has_booking = True
                    if r["show_end_dt"] < day_start <= r["ready_dt"]: in_turnaround = True
                    bookings.append({"name": r["name"], "customer": r["customer"], "event_code": r["event_code"], "status": r["status"], "qty": r["qty"], "load_out": str(r["start_dt"])[:16], "ready_again": str(r["ready_dt"])[:16]})
            cells.append({"date": str(d), "free": total_fleet - booked_qty, "booked": booked_qty, "total": total_fleet, "in_turnaround": in_turnaround, "bookings": bookings})
        if not (booked_only and not has_booking):
            rows.append({"item_code": it.name, "item_name": it.item_name, "item_group": it.item_group, "total_fleet": total_fleet, "quarantine": st["quarantine"], "cells": cells})

    return {"dates": [str(d) for d in dates], "rows": rows}
