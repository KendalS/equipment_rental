import re
from datetime import datetime, time, timedelta
import frappe
from frappe.utils import flt, get_datetime, get_time, now_datetime
from equipment_rental.project_tasks import _compute_item_mins

def _extract_res_name(row):
    if getattr(row, "rental_reservation", None):
        return row.rental_reservation
    if getattr(row, "task", None):
        linked = frappe.db.get_value("Task", row.task, "rental_reservation")
        if linked:
            return linked
        subj = frappe.db.get_value("Task", row.task, "subject") or ""
        m = re.search(r"(RES-\d{4}-\d+)", subj)
        if m and frappe.db.exists("Rental Reservation", m.group(1)):
            return m.group(1)
    for val in (getattr(row, "project", None), getattr(row, "description", None)):
        if val:
            m = re.search(r"(RES-\d{4}-\d+)", str(val))
            if m and frappe.db.exists("Rental Reservation", m.group(1)):
                return m.group(1)
    return None

def _calc_labor_hours(doc):
    prep_mins, install_mins, recovery_mins, checkin_mins = _compute_item_mins(doc)
    return (
        round(max(prep_mins / 60.0, 0.25), 2),
        round(install_mins / 60.0, 2),
        round(recovery_mins / 60.0, 2),
        round(max(checkin_mins / 60.0, 0.25), 2),
    )


def default_include_site_install(doc, method=None):
    if not doc.is_new() or getattr(doc, "include_site_install", 0):
        return
    for row in (doc.items or []):
        if row.item_code and frappe.db.get_value("Item", row.item_code, "requires_install"):
            doc.include_site_install = 1
            return

def subtract_working_hours(anchor_dt: datetime, hours_to_subtract: float, open_t: time, close_t: time) -> datetime:
    remaining = flt(hours_to_subtract)
    cursor = anchor_dt
    while remaining > 0.001:
        day_open = datetime.combine(cursor.date(), open_t)
        day_close = datetime.combine(cursor.date(), close_t)
        if cursor > day_close:
            cursor = day_close
        elif cursor <= day_open:
            prev_day = cursor.date() - timedelta(days=1)
            while prev_day.weekday() >= 5:
                prev_day -= timedelta(days=1)
            cursor = datetime.combine(prev_day, close_t)
            continue
        avail = (cursor - day_open).total_seconds() / 3600.0
        if avail >= remaining:
            return cursor - timedelta(hours=remaining)
        remaining -= avail
        prev_day = cursor.date() - timedelta(days=1)
        while prev_day.weekday() >= 5:
            prev_day -= timedelta(days=1)
        cursor = datetime.combine(prev_day, close_t)
    return cursor

def ensure_reservation_tasks(doc, method=None):
    if doc.docstatus == 2 or doc.status not in ("Confirmed", "Pre-Staged", "Dispatched"):
        return
    prep_hrs, install_hrs, recovery_hrs, checkin_hrs = _calc_labor_hours(doc)
    cust_name = frappe.db.get_value("Customer", doc.customer, "customer_name") or doc.customer or ""
    ev = f" ({doc.event_code})" if getattr(doc, "event_code", None) else ""
    settings = frappe.get_single("Rental Settings")
    project = getattr(doc, "project", None) or settings.get("rental_operations_project")

    load_out_dt = get_datetime(doc.load_out_datetime) if doc.load_out_datetime else now_datetime()
    show_end_dt = get_datetime(doc.show_end_datetime) if doc.show_end_datetime else load_out_dt

    ready_buffer_hrs = flt(settings.get("prep_ready_buffer_hours") or 2.0)
    open_t = get_time(settings.get("workshop_open_time") or "07:30:00")
    close_t = get_time(settings.get("workshop_close_time") or "16:00:00")

    prep_end_dt = subtract_working_hours(load_out_dt, ready_buffer_hrs, open_t, close_t)
    prep_start_dt = subtract_working_hours(prep_end_dt, prep_hrs, open_t, close_t)

    deliv_hrs = round(flt(getattr(doc, "delivery_roundtrip_hours", 0) or 1.0), 2)
    pick_hrs = round(flt(getattr(doc, "pickup_roundtrip_hours", 0) or 1.0), 2)
    deliv_start_dt = load_out_dt - timedelta(hours=deliv_hrs)
    pickup_duration_hrs = round(pick_hrs + recovery_hrs, 2)
    pick_end_dt = show_end_dt + timedelta(hours=pickup_duration_hrs)
    checkin_end_dt = pick_end_dt + timedelta(hours=checkin_hrs)

    is_event = bool(getattr(doc, "event_code", None))
    specs = [
        ("[PREP]", "Rental", prep_start_dt, prep_end_dt, prep_hrs, "Tier 4 (25) - Flexible Capacity"),
    ]
    if (doc.fulfillment_type or "").upper() == "DELIVERY":
        specs.append(("[DELIVERY]", "Delivery", deliv_start_dt, load_out_dt, deliv_hrs, "Tier 1 (100) - Event/Window Cliff" if is_event else "Tier 2 (75) - Builder Handover"))
        if getattr(doc, "include_site_install", 0) and install_hrs > 0:
            install_end_dt = load_out_dt + timedelta(hours=install_hrs)
            specs.append(("[INSTALL]", "Rental", load_out_dt, install_end_dt, install_hrs, "Tier 4 (25) - Flexible Capacity"))
        specs.append(("[PICKUP]", "Delivery", show_end_dt, pick_end_dt, pickup_duration_hrs, "Tier 1 (100) - Event/Window Cliff" if is_event else "Tier 3 (50) - Movable Vendor/Prep"))
    specs.append(("[CHECK-IN]", "Rental", pick_end_dt, checkin_end_dt, checkin_hrs, "Tier 4 (25) - Flexible Capacity"))

    created = []
    for prefix, track, s_dt, e_dt, exp_hrs, tier in specs:
        if frappe.db.sql("SELECT name FROM `tabTask` WHERE rental_reservation=%s AND subject LIKE %s LIMIT 1", (doc.name, f"{prefix} %")):
            continue
        t_status = "Completed" if (prefix == "[PREP]" and getattr(doc, "pre_staged", 0)) else "Open"
        t = frappe.get_doc({
            "doctype": "Task", "subject": f"{prefix} {doc.name} ? {cust_name}{ev}",
            "project": project, "rental_reservation": doc.name, "work_stream": "Rent",
            "workbench_track": track, "commitment_tier": tier, "scheduled_start_dt": s_dt,
            "scheduled_end_dt": e_dt, "status": t_status, "exp_start_date": s_dt.date(),
            "exp_end_date": e_dt.date(), "expected_time": exp_hrs,
            "description": f"Workbench: {track} | Ready window: {s_dt} ? {e_dt}",
        })
        t.insert(ignore_permissions=True)
        created.append(t.name)
    if created:
        doc.add_comment("Info", f"Auto-created workbench tasks: <b>{', '.join(created)}</b>")

def on_timesheet_submit(doc, method=None):
    for row in (doc.time_logs or []):
        res_name = _extract_res_name(row)
        task_name = getattr(row, "task", None)
        subj = (frappe.db.get_value("Task", task_name, "subject") or "") if task_name else ""
        act = f"{getattr(row, 'activity_type', '')} {subj}".lower()
        task_closed = bool(getattr(row, "completed", 0))
        if task_name and task_closed:
            frappe.db.set_value("Task", task_name, "status", "Completed")
        if res_name and (task_closed or not task_name):
            st, pre_staged = frappe.db.get_value("Rental Reservation", res_name, ["status", "pre_staged"]) or ("", 0)
            if st in ("Confirmed", "Quoted") and not pre_staged and "check" not in act and "return" not in act:
                frappe.db.set_value("Rental Reservation", res_name, "pre_staged", 1)
                frappe.get_doc("Rental Reservation", res_name).add_comment("Info", f"Auto-marked <b>Pre-Staged</b> via Timesheet <b>{doc.name}</b> ({row.hours or 0}h).")

def on_task_update(doc, method=None):
    if doc.status != "Completed":
        return
    res_name = getattr(doc, "rental_reservation", None)
    if not res_name:
        m = re.search(r"(RES-\d{4}-\d+)", f"{doc.name} {doc.subject or ''}")
        if m and frappe.db.exists("Rental Reservation", m.group(1)):
            res_name = m.group(1)
    if res_name and "[PREP]" in (doc.subject or ""):
        st, pre_staged = frappe.db.get_value("Rental Reservation", res_name, ["status", "pre_staged"]) or ("", 0)
        if st in ("Confirmed", "Quoted") and not pre_staged:
            frappe.db.set_value("Rental Reservation", res_name, "pre_staged", 1)
            frappe.get_doc("Rental Reservation", res_name).add_comment("Info", f"Auto-marked <b>Pre-Staged</b> upon Task <b>{doc.name}</b> completion.")
