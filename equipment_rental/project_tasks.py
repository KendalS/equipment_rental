import frappe
from frappe.utils import flt, getdate, add_to_date

def _compute_item_mins(res_doc):
    prep_m, inst_m, rec_m, chk_m = 0.0, 0.0, 0.0, 0.0
    for row in (res_doc.items or []):
        qty = flt(row.qty)
        if not row.item_code or qty <= 0:
            continue
        vals = frappe.db.get_value(
            "Item", row.item_code,
            ["prep_mins_per_unit", "install_mins_per_unit", "recovery_mins_per_unit", "checkin_mins_per_unit"],
            as_dict=True
        ) or {}
        prep_m += qty * flt(vals.get("prep_mins_per_unit"))
        inst_m += qty * flt(vals.get("install_mins_per_unit"))
        rec_m += qty * flt(vals.get("recovery_mins_per_unit"))
        chk_m += qty * flt(vals.get("checkin_mins_per_unit"))
    return round(prep_m, 1), round(inst_m, 1), round(rec_m, 1), round(chk_m, 1)

def ensure_rental_project_and_tasks(doc, method=None):
    """Creates 1 ERPNext Project per confirmed Rental Reservation + 4 to 6 native Tasks."""
    if doc.docstatus != 1 or doc.status not in ("Confirmed", "Pre-Staged", "Dispatched", "Partially Returned", "Overdue"):
        return
    if getattr(doc, "project", None) and frappe.db.exists("Project", doc.project):
        return

    company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
    proj_title = f"{doc.name} - {doc.customer}"
    proj = frappe.get_doc({
        "doctype": "Project",
        "project_name": proj_title[:140],
        "company": company,
        "customer": doc.customer,
        "sales_order": getattr(doc, "sales_order", None),
        "cost_center": doc.event_code if (getattr(doc, "event_code", None) and frappe.db.exists("Cost Center", doc.event_code)) else None,
        "expected_start_date": getdate(add_to_date(doc.load_out_datetime, days=-1)) if doc.load_out_datetime else None,
        "expected_end_date": getdate(add_to_date(doc.show_end_datetime, days=1)) if doc.show_end_datetime else None,
    })
    proj.insert(ignore_permissions=True)
    frappe.db.set_value("Rental Reservation", doc.name, "project", proj.name, update_modified=False)
    doc.project = proj.name

    prep_m, inst_m, rec_m, chk_m = _compute_item_mins(doc)
    crew = 2 if "2" in str(getattr(doc, "delivery_crew_size", "1")) else 1
    deliv_hrs = round(flt(getattr(doc, "delivery_round_trip_hrs", 0)) * crew, 2)
    pick_hrs = round(flt(getattr(doc, "pickup_round_trip_hrs", 0)) * crew, 2)

    load_dt = doc.load_out_datetime
    end_dt = doc.show_end_datetime
    prep_date = getdate(add_to_date(load_dt, days=-1)) if load_dt else None
    out_date = getdate(load_dt) if load_dt else None
    in_date = getdate(end_dt) if end_dt else None
    chk_date = getdate(add_to_date(end_dt, days=1)) if end_dt else None

    task_specs = [
        ("PREP", f"[PREP] {doc.name} - {doc.customer}", round(prep_m / 60.0, 2), prep_date, prep_date),
        ("DELIVERY", f"[DELIVERY] {doc.name} - {doc.customer}", deliv_hrs, out_date, out_date),
    ]
    if inst_m > 0:
        task_specs.append(("INSTALL", f"[INSTALL] {doc.name} - {doc.customer}", round(inst_m / 60.0, 2), out_date, out_date))
    if rec_m > 0:
        task_specs.append(("RECOVERY", f"[RECOVERY] {doc.name} - {doc.customer}", round(rec_m / 60.0, 2), in_date, in_date))
    task_specs.extend([
        ("PICKUP", f"[PICKUP] {doc.name} - {doc.customer}", pick_hrs, in_date, in_date),
        ("CHECK-IN", f"[CHECK-IN] {doc.name} - {doc.customer}", round(chk_m / 60.0, 2), chk_date, chk_date),
    ])

    for code, subj, exp_hrs, s_date, e_date in task_specs:
        t = frappe.get_doc({
            "doctype": "Task",
            "subject": subj[:140],
            "project": proj.name,
            "expected_time": exp_hrs,
            "exp_start_date": s_date,
            "exp_end_date": e_date,
            "description": f"Auto-generated {code} task for Rental Reservation {doc.name}"
        })
        t.insert(ignore_permissions=True)

def on_task_status_change(doc, method=None):
    """Syncs [PREP] -> Pre-Staged and [CHECK-IN] -> Closed back onto Rental Reservation & Sales Order."""
    if doc.status != "Completed" or not doc.project:
        return
    res_name = frappe.db.get_value("Rental Reservation", {"project": doc.project, "docstatus": 1}, "name")
    if not res_name:
        return
    res = frappe.get_doc("Rental Reservation", res_name)
    subj = (doc.subject or "").upper()
    new_status = None
    if subj.startswith("[PREP]") and res.status == "Confirmed":
        new_status = "Pre-Staged"
    elif subj.startswith("[CHECK-IN]") and res.status in ("Checked-In", "Dispatched", "Partially Returned", "Overdue"):
        outstanding = sum(flt(r.outstanding_qty) for r in (res.items or []))
        if outstanding <= 0:
            new_status = "Closed"

    if new_status:
        frappe.db.set_value("Rental Reservation", res.name, "status", new_status, update_modified=True)
        if getattr(res, "sales_order", None) and frappe.db.exists("Sales Order", res.sales_order):
            frappe.db.set_value("Sales Order", res.sales_order, "rental_operational_status", new_status, update_modified=False)

@frappe.whitelist()
def get_reservation_task_badges(reservation_name):
    """Returns Prep, Install, Recovery, and Check-In minute badges & completion flags for Dispatch Board."""
    res = frappe.get_doc("Rental Reservation", reservation_name)
    prep_m, inst_m, rec_m, chk_m = _compute_item_mins(res)
    completed = set()
    if getattr(res, "project", None):
        for t in frappe.get_all("Task", filters={"project": res.project}, fields=["subject", "status"]):
            if t.status == "Completed":
                s = (t.subject or "").upper()
                for tag in ("PREP", "INSTALL", "RECOVERY", "CHECK-IN"):
                    if s.startswith(f"[{tag}]"):
                        completed.add(tag)
    return {
        "prep": {"mins": prep_m, "done": "PREP" in completed},
        "install": {"mins": inst_m, "done": "INSTALL" in completed, "visible": inst_m > 0},
        "recovery": {"mins": rec_m, "done": "RECOVERY" in completed, "visible": rec_m > 0},
        "checkin": {"mins": chk_m, "done": "CHECK-IN" in completed},
    }
