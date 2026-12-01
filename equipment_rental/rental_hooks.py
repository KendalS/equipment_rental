import re, frappe

P_ITEM_COL = None
C_ITEM_COL = None
P_ROW_COL = None
C_ROW_COL = None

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
    prep_mins, checkin_mins = 0.0, 0.0
    for it in (doc.items or []):
        qty = float(it.qty or 0)
        p_m = getattr(it, P_ROW_COL, None) if P_ROW_COL else None
        c_m = getattr(it, C_ROW_COL, None) if C_ROW_COL else None
        if p_m is None and P_ITEM_COL:
            p_m = frappe.db.get_value("Item", it.item_code, P_ITEM_COL)
        if c_m is None and C_ITEM_COL:
            c_m = frappe.db.get_value("Item", it.item_code, C_ITEM_COL)
        prep_mins += float(p_m or 0) * qty
        checkin_mins += float(c_m or 0) * qty
    return round(prep_mins / 60.0, 2), round(checkin_mins / 60.0, 2)

def ensure_reservation_tasks(doc, method=None):
    if doc.docstatus == 2 or doc.status not in ("Confirmed", "Pre-Staged", "Dispatched"):
        return
    prep_hrs, checkin_hrs = _calc_labor_hours(doc)
    cust_name = frappe.db.get_value("Customer", doc.customer, "customer_name") or doc.customer or ""
    ev = f" ({doc.event_code})" if getattr(doc, "event_code", None) else ""
    out_date = str(doc.load_out_datetime)[:10] if doc.load_out_datetime else None
    in_date = str(doc.show_end_datetime)[:10] if doc.show_end_datetime else out_date

    specs = [
        ("[PREP]", out_date, prep_hrs),
        ("[CHECK-IN]", in_date, checkin_hrs),
    ]
    if (doc.fulfillment_type or "").upper() == "DELIVERY":
        specs.insert(1, ("[DELIVERY]", out_date, 0.0))
        specs.insert(2, ("[PICKUP]", in_date, 0.0))

    created = []
    for prefix, due_dt, exp_hrs in specs:
        exists = frappe.db.sql(
            "SELECT name FROM `tabTask` WHERE rental_reservation=%s AND subject LIKE %s LIMIT 1",
            (doc.name, f"{prefix} %")
        )
        if exists:
            continue
        t_status = "Completed" if (prefix == "[PREP]" and doc.pre_staged) else "Open"
        t = frappe.get_doc({
            "doctype": "Task",
            "subject": f"{prefix} {doc.name} ? {cust_name}{ev}",
            "rental_reservation": doc.name,
            "status": t_status,
            "exp_end_date": due_dt,
            "expected_time": exp_hrs,
            "description": f"Auto-generated workbench task for {doc.name} ({doc.fulfillment_type or 'PICKUP'}). Items: {len(doc.items or [])} line(s)."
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

        if not res_name:
            continue

        if task_closed or not task_name:
            st, pre_staged = frappe.db.get_value("Rental Reservation", res_name, ["status", "pre_staged"]) or ("", 0)
            if st in ("Confirmed", "Quoted") and not pre_staged and "check" not in act and "return" not in act:
                frappe.db.set_value("Rental Reservation", res_name, "pre_staged", 1)
                frappe.get_doc("Rental Reservation", res_name).add_comment(
                    "Info", f"Auto-marked <b>Pre-Staged</b> via Timesheet <b>{doc.name}</b> ({row.hours or 0}h)."
                )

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
            frappe.get_doc("Rental Reservation", res_name).add_comment(
                "Info", f"Auto-marked <b>Pre-Staged</b> upon Task <b>{doc.name}</b> completion."
            )
