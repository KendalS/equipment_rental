
def _enrich_dispatch_badges(rows):
    from equipment_rental.project_tasks import get_reservation_task_badges
    from frappe.utils import flt
    for r in (rows or []):
        name = r.get("name")
        if not name:
            continue
        try:
            b = get_reservation_task_badges(name)
            r["prep_mins"] = b["prep"]["mins"]
            r["prep_done"] = b["prep"]["done"]
            r["install_mins"] = b["install"]["mins"]
            r["install_done"] = b["install"]["done"]
            r["recovery_mins"] = b["recovery"]["mins"]
            r["recovery_done"] = b["recovery"]["done"]
            r["checkin_mins"] = b["checkin"]["mins"]
            r["checkin_done"] = b["checkin"]["done"]
        except Exception:
            pass
        if not r.get("prep_mins") or not r.get("checkin_mins"):
            for it in frappe.get_all("Rental Reservation Item", filters={"parent": name}, fields=["item_code", "qty"]):
                idef = frappe.db.get_value("Item", it.item_code, ["prep_mins_per_unit", "checkin_mins_per_unit"], as_dict=True) or {}
                if not r.get("prep_mins"):
                    r["prep_mins"] = int(r.get("prep_mins", 0) + flt(idef.get("prep_mins_per_unit")) * flt(it.qty))
                if not r.get("checkin_mins"):
                    r["checkin_mins"] = int(r.get("checkin_mins", 0) + flt(idef.get("checkin_mins_per_unit")) * flt(it.qty))
        vals = frappe.db.get_value(
            "Rental Reservation", name,
            ["delivery_crew_size", "delivery_round_trip_hrs", "pickup_round_trip_hrs"],
            as_dict=True
        ) or {}
        if vals.get("delivery_crew_size"):
            r["crew"] = 2 if "2" in str(vals.get("delivery_crew_size")) else 1
        r["delivery_mins"] = int(round(flt(vals.get("delivery_round_trip_hrs")) * 60))
        r["pickup_mins"] = int(round(flt(vals.get("pickup_round_trip_hrs")) * 60))
        subs = frappe.get_all("Rental Reservation Item", filters={"parent": name}, fields=["qty","fulfillment_source","subhire_qty","is_special_subhire"])
        u = sum(flt(x.subhire_qty or (x.qty if (x.fulfillment_source=="Sub-Hire" or x.is_special_subhire) else 0)) for x in subs)
        r["has_subhire"], r["subhire_units"] = (1 if u > 0 else 0), int(round(u))
    return rows

import frappe
from frappe.utils import getdate, add_days, get_datetime, flt
from datetime import datetime

def _resolve_range(preset, custom_start=None, custom_end=None):
    today = getdate()
    if preset == "today":
        return today, today
    if preset == "tomorrow":
        t = add_days(today, 1)
        return t, t
    if preset == "next_7":
        return today, add_days(today, 6)
    if preset == "custom" and custom_start and custom_end:
        return getdate(custom_start), getdate(custom_end)
    return today, add_days(today, 13)

@frappe.whitelist()
def get_dispatch_board(out_preset="next_14", out_start=None, out_end=None, out_type="ALL",
                       in_preset="next_14", in_start=None, in_end=None, in_type="ALL"):
    today = getdate()
    now_dt = datetime.now()
    o_s, o_e = _resolve_range(out_preset, out_start, out_end)
    i_s, i_e = _resolve_range(in_preset, in_start, in_end)

    rows = frappe.db.sql("""
        SELECT name, customer, event_code, status, fulfillment_type,
               load_out_datetime, show_end_datetime, ready_again_datetime,
               delivery_crew_size,
               GREATEST(IFNULL(ppe_required, 0), IFNULL(mandatory_ppe_required, 0)) AS mandatory_ppe_required,
               delivery_instructions,
               CASE WHEN IFNULL(instructions_acknowledged, 0) = 1 OR instructions_acknowledged_at IS NOT NULL THEN 1 ELSE 0 END AS is_acked
        FROM `tabRental Reservation`
        WHERE docstatus < 2 AND IFNULL(status, 'Draft') NOT IN ('Cancelled', 'Closed', 'Completed', 'Expired')
    """, as_dict=True)

    names = [r.name for r in rows]
    items_map = {}
    if names:
        for it in frappe.db.sql("""
            SELECT parent, item_code, qty, returned_qty
            FROM `tabRental Reservation Item`
            WHERE parent IN %s ORDER BY idx asc
        """, (tuple(names),), as_dict=True):
            items_map.setdefault(it.parent, []).append(it)

    going_out, coming_back, late_out, late_in = [], [], [], []

    for r in rows:
        ftype = r.fulfillment_type or "Delivery & Pickup"
        out_is_deliv = ftype in ("Delivery & Pickup", "Delivery Only (Customer Return)")
        in_is_deliv = ftype in ("Delivery & Pickup", "Customer Pickup (Monart Collection)")

        ritems = items_map.get(r.name, [])
        item_summary = ", ".join(f"{int(flt(x.qty))}x {x.item_code}" for x in ritems) or "No items"
        raw_status = r.status or "Draft"
        out_status = raw_status
        in_status = "Checked-In" if raw_status == "Returned" else out_status

        if r.load_out_datetime:
            ldt = get_datetime(r.load_out_datetime)
            ldate = ldt.date()
            rec_out = {
                "name": r.name, "customer": r.customer or "", "event_code": r.event_code or "",
                "status": out_status, "fulfillment_type": ftype,
                "mode": "Delivery" if out_is_deliv else "Customer Pickup",
                "dt": str(ldt)[:16], "date": str(ldate), "time": ldt.strftime("%I:%M %p").lstrip("0"),
                "items": item_summary, "pre_staged": int(raw_status == "Pre-Staged"),
                "crew": 2 if "2" in str(r.delivery_crew_size or "") else (1 if r.delivery_crew_size else 0), "prep_mins": 0,
                "ppe": int(r.mandatory_ppe_required or 0), "ppe_unacked": int(bool(int(r.mandatory_ppe_required or 0)) and not r.is_acked), "urgent_unpaid": int(raw_status == "Quoted" and (ldt - now_dt).total_seconds() <= 48 * 3600), "notes": r.delivery_instructions or ""
            }
            if raw_status in ("Draft", "Quoted", "Confirmed") and ldt < now_dt:
                late_out.append(rec_out)
            if o_s <= ldate <= o_e and raw_status != "Returned":
                if out_type == "ALL" or (out_type == "DELIVERY" and out_is_deliv) or (out_type == "PICKUP" and not out_is_deliv):
                    going_out.append(rec_out)

        if r.show_end_datetime:
            sdt = get_datetime(r.show_end_datetime)
            sdate = sdt.date()
            rec_in = {
                "name": r.name, "customer": r.customer or "", "event_code": r.event_code or "",
                "status": in_status, "fulfillment_type": ftype,
                "mode": "Monart Pickup" if in_is_deliv else "Customer Return",
                "dt": str(sdt)[:16], "date": str(sdate), "time": sdt.strftime("%I:%M %p").lstrip("0"),
                "items": item_summary, "crew": 2 if "2" in str(r.delivery_crew_size or "") else (1 if r.delivery_crew_size else 0),
                "checkin_mins": 0, "notes": r.delivery_instructions or ""
            }
            if raw_status in ("Dispatched", "Partially Returned") and sdt < now_dt:
                late_in.append(rec_in)
            if i_s <= sdate <= i_e:
                if in_type == "ALL" or (in_type == "DELIVERY" and in_is_deliv) or (in_type == "PICKUP" and not in_is_deliv):
                    coming_back.append(rec_in)

    going_out.sort(key=lambda x: x["dt"])
    coming_back.sort(key=lambda x: x["dt"])

    return {
        "today": str(today), "tomorrow": str(add_days(today, 1)),
        "going_out": _enrich_dispatch_badges(going_out), "coming_back": _enrich_dispatch_badges(coming_back),
        "late_out": _enrich_dispatch_badges(late_out), "late_in": _enrich_dispatch_badges(late_in)
    }
