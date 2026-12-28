import frappe
from frappe.utils import getdate, get_datetime, add_days, cint, flt, now_datetime

def _range(preset, start_s, end_s, today_d):
    if preset == "today":
        return today_d, today_d
    if preset == "tomorrow":
        t = add_days(today_d, 1)
        return t, t
    if preset == "next_7":
        return today_d, add_days(today_d, 7)
    if preset == "custom" and start_s and end_s:
        return getdate(start_s), getdate(end_s)
    return today_d, add_days(today_d, 14)

@frappe.whitelist()
def get_dispatch_board(out_preset="next_14", out_start="", out_end="", out_type="ALL", in_preset="next_14", in_start="", in_end="", in_type="ALL"):
    now_dt = now_datetime()
    today_d = getdate(now_dt)
    tmrw_d = add_days(today_d, 1)
    o_s, o_e = _range(out_preset, out_start, out_end, today_d)
    i_s, i_e = _range(in_preset, in_start, in_end, today_d)

    rows = frappe.get_all(
        "Rental Reservation",
        filters={"status": ["not in", ["Cancelled", "Closed"]], "docstatus": ["<", 2]},
        fields=["name", "customer", "status", "fulfillment_type", "load_out_datetime", "show_end_datetime", "project", "delivery_instructions", "mandatory_ppe_required"],
        order_by="load_out_datetime asc"
    )
    names = [r.name for r in rows]
    items_map, unass_map = {}, {}
    if names:
        for it in frappe.db.sql("SELECT parent, item_code, qty FROM `tabRental Reservation Item` WHERE parent IN %s ORDER BY idx asc", (tuple(names),), as_dict=True):
            items_map.setdefault(it.parent, []).append(it)
        for tk in frappe.get_all("Task", filters={"rental_reservation": ["in", names], "status": ["not in", ["Completed", "Cancelled"]], "assigned_employee": ["is", "not set"]}, fields=["rental_reservation", "subject"]):
            stg = "DELIVERY" if "[DELIVERY" in (tk.subject or "") else ("PICKUP" if "[PICKUP" in (tk.subject or "") else ("PREP" if "[PREP" in (tk.subject or "") else "Crew"))
            unass_map.setdefault(tk.rental_reservation, []).append(stg)
    going_out, coming_back, late_out, late_in = [], [], [], []
    for r in rows:
        ftype = r.fulfillment_type or "Delivery & Pickup"
        out_is_deliv = ftype in ("Delivery & Pickup", "Delivery Only (Customer Return)")
        in_is_deliv = ftype in ("Delivery & Pickup", "Customer Pickup (Collection)", "Customer Pickup (Monart Collection)")
        raw_status = r.status or "Draft"
        ritems = items_map.get(r.name, [])
        item_summary = ", ".join(f"{int(flt(x.qty))}x {x.item_code}" for x in ritems)
        unass_stgs = unass_map.get(r.name, [])

        if r.load_out_datetime:
            ldt = get_datetime(r.load_out_datetime)
            ldate = getdate(ldt)
            rec_out = {
                "name": r.name, "customer": (r.customer or "").replace("&amp;", "&"), "event_code": r.project or "",
                "status": raw_status, "date": str(ldate), "time": ldt.strftime("%-I:%M %p"), "dt": ldt.strftime("%d-%m-%Y %H:%M"),
                "mode": "Delivery" if out_is_deliv else "Customer Pickup", "items": item_summary,
                "crew": 2 if out_is_deliv else 0, "delivery_mins": 120 if out_is_deliv else 0,
                "prep_mins": 0, "install_mins": 0, "install_done": 0, "pre_staged": int(raw_status == "Pre-Staged"),
                "has_subhire": 0, "subhire_units": 0, "ppe": int(cint(r.mandatory_ppe_required) > 0), "ppe_unacked": 0,
                "urgent_unpaid": int(raw_status == "Quoted" and (ldt - now_dt).total_seconds() <= 48 * 3600),
                "unassigned_urgent": int(bool(unass_stgs) and raw_status in ("Draft", "Quoted", "Confirmed", "Pre-Staged")),
                "unassigned_stages": ", ".join(dict.fromkeys(unass_stgs)), "notes": r.delivery_instructions or ""
            }
            if raw_status in ("Draft", "Quoted", "Confirmed", "Pre-Staged") and ldt < now_dt:
                late_out.append(rec_out)
            if o_s <= ldate <= o_e and raw_status not in ("Dispatched", "Returned"):
                if out_type == "ALL" or (out_type == "DELIVERY" and out_is_deliv) or (out_type == "PICKUP" and not out_is_deliv):
                    going_out.append(rec_out)

        if r.show_end_datetime:
            sdt = get_datetime(r.show_end_datetime)
            sdate = getdate(sdt)
            rec_in = {
                "name": r.name, "customer": (r.customer or "").replace("&amp;", "&"), "event_code": r.project or "",
                "status": raw_status, "date": str(sdate), "time": sdt.strftime("%-I:%M %p"), "dt": sdt.strftime("%d-%m-%Y %H:%M"),
                "mode": "Collection" if in_is_deliv else "Customer Return", "items": item_summary,
                "crew": 2 if in_is_deliv else 0, "pickup_mins": 120 if in_is_deliv else 0,
                "recovery_mins": 0, "recovery_done": 0, "checkin_mins": 0,
                "has_subhire": 0, "subhire_units": 0, "ppe": 0, "ppe_unacked": 0,
                "urgent_unpaid": 0, "unassigned_urgent": 0, "unassigned_stages": "", "notes": r.delivery_instructions or ""
            }
            if raw_status in ("Draft", "Quoted", "Confirmed", "Pre-Staged", "Dispatched") and sdt < now_dt:
                late_in.append(rec_in)
            if i_s <= sdate <= i_e and raw_status != "Returned":
                if in_type == "ALL" or (in_type == "DELIVERY" and in_is_deliv) or (in_type == "PICKUP" and not in_is_deliv):
                    coming_back.append(rec_in)

    coming_back.sort(key=lambda x: (x["date"], x["dt"]))
    return {"today": str(today_d), "tomorrow": str(tmrw_d), "going_out": going_out, "coming_back": coming_back, "late_out": late_out, "late_in": late_in}