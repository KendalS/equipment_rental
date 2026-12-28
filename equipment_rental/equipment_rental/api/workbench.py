import frappe
from frappe.utils import flt, get_datetime, now_datetime

@frappe.whitelist()
def get_workbench_queue(workbench: str = "My Workbenches", employee: str | None = None):
    emp = _resolve_employee(employee)
    subscribed_tracks = _get_employee_workbenches(emp)

    filters = {"status": ["in", ["Open", "Working"]], "work_stream": "Rental Ops"}
    if workbench in ("Rental", "Delivery"):
        filters["workbench_track"] = workbench
    elif subscribed_tracks:
        filters["workbench_track"] = ["in", subscribed_tracks]

    tasks = frappe.get_all(
        "Task",
        filters=filters,
        fields=["name", "subject", "status", "workbench_track", "rental_reservation", "scheduled_start_dt", "scheduled_end_dt", "expected_time", "commitment_tier"],
    )

    now = now_datetime()
    warn_mins = flt(frappe.db.get_single_value("Rental Settings", "changeover_warning_mins") or 30)
    active_task = _get_running_timer_task(emp)

    enriched, lookahead_4h, changeover_alert = [], [], None
    for t in tasks:
        start_dt = get_datetime(t.scheduled_start_dt) if t.scheduled_start_dt else now
        end_dt = get_datetime(t.scheduled_end_dt) if t.scheduled_end_dt else now
        mins_to_start = (start_dt - now).total_seconds() / 60.0

        res_info = frappe.db.get_value("Rental Reservation", t.rental_reservation, ["payment_cleared", "pre_staged", "load_out_datetime"], as_dict=True) or {}

        score = (10000 if t.name == active_task else 0) + (400 if "Tier 1" in (t.commitment_tier or "") else 0)
        if end_dt < now:
            score += 5000
        elif mins_to_start <= 0:
            score += 3500
        elif mins_to_start <= 240:
            score += 2200
        elif start_dt.date() == now.date():
            score += 1200

        t["priority_score"] = score
        t["mins_to_start"] = round(mins_to_start)
        t["unpaid_lock"] = bool(t.subject.startswith("[DELIVERY]") and not res_info.get("payment_cleared") and res_info.get("load_out_datetime") and (get_datetime(res_info["load_out_datetime"]) - now).total_seconds() <= 172800)
        t["pre_staged"] = bool(res_info.get("pre_staged"))
        enriched.append(t)

        if 0 < mins_to_start <= 240 and t.name != active_task:
            lookahead_4h.append(t)
        if mins_to_start <= warn_mins and t.name != active_task and not t["unpaid_lock"]:
            if not changeover_alert or mins_to_start < changeover_alert["mins_to_start"]:
                changeover_alert = {"task": t, "mins_to_start": round(mins_to_start), "severity": "due_now" if mins_to_start <= 0 else "approaching"}

    enriched.sort(key=lambda x: (-x["priority_score"], x["scheduled_start_dt"] or now))
    lookahead_4h.sort(key=lambda x: x["mins_to_start"])

    return {
        "employee": emp,
        "employee_name": frappe.db.get_value("Employee", emp, "employee_name") if emp else frappe.session.user,
        "subscribed_workbenches": subscribed_tracks,
        "active_task": active_task,
        "changeover_alert": changeover_alert,
        "lookahead_4h": lookahead_4h,
        "tasks": enriched,
    }

@frappe.whitelist()
def switch_timer(target_task: str | None = None, employee: str | None = None):
    emp = _resolve_employee(employee)
    now = now_datetime()

    open_rows = frappe.db.sql(
        "SELECT tsd.name, tsd.from_time FROM `tabTimesheet Detail` tsd JOIN `tabTimesheet` ts ON ts.name = tsd.parent WHERE ts.employee = %s AND ts.docstatus = 0 AND tsd.to_time IS NULL",
        (emp,),
        as_dict=True,
    )
    for row in open_rows:
        hrs = max((now - get_datetime(row.from_time)).total_seconds() / 3600.0, 0.01)
        frappe.db.set_value("Timesheet Detail", row.name, {"to_time": now, "hours": round(hrs, 4)})

    if target_task:
        task_doc = frappe.get_doc("Task", target_task)
        if task_doc.status == "Open":
            task_doc.db_set("status", "Working")
        ts_name = frappe.db.get_value("Timesheet", {"employee": emp, "docstatus": 0}, "name")
        ts = frappe.get_doc("Timesheet", ts_name) if ts_name else frappe.get_doc({"doctype": "Timesheet", "employee": emp})
        ts.append("time_logs", {
            "task": task_doc.name, "project": task_doc.project, "from_time": now,
            "labor_category": "Transit / Travel" if task_doc.workbench_track == "Delivery" else "Productive Work",
        })
        ts.save(ignore_permissions=True)

    return {"status": "ok", "active_task": target_task}

@frappe.whitelist()
def complete_workbench_task(task_name: str, employee: str | None = None, mark_pre_staged: int = 1):
    switch_timer(target_task=None, employee=employee)
    task = frappe.get_doc("Task", task_name)
    task.db_set("status", "Completed")

    if task.rental_reservation:
        res = frappe.db.sql("SELECT SUM(hours) FROM `tabTimesheet Detail` WHERE task = %s", (task.name,))
        total_mins = round(flt(res[0][0] if res else 0) * 60.0, 1)
        if task.subject.startswith("[PREP]"):
            updates = {"total_prep_mins": total_mins}
            if int(mark_pre_staged):
                updates["pre_staged"] = 1
            frappe.db.set_value("Rental Reservation", task.rental_reservation, updates)
        elif task.subject.startswith("[CHECK-IN]"):
            frappe.db.set_value("Rental Reservation", task.rental_reservation, "total_checkin_mins", total_mins)

    return {"status": "completed", "task": task.name}

@frappe.whitelist()
def verify_kiosk_pin(pin: str):
    for e in frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "employee_name", "kiosk_pin"]):
        if e.kiosk_pin and str(e.kiosk_pin).strip() == str(pin).strip():
            return {"employee": e.name, "employee_name": e.employee_name}
    frappe.throw("Invalid 4-digit PIN")

def _resolve_employee(employee: str | None) -> str:
    if employee:
        return employee
    emp = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")
    if not emp:
        frappe.throw("No active Employee linked to current user. Use Switch User / PIN.")
    return emp

def _get_employee_workbenches(emp: str) -> list[str]:
    raw = frappe.db.get_value("Employee", emp, "workbench_memberships") or ""
    tracks = [t.strip() for t in raw.split(",") if t.strip() in ("Rental", "Delivery")]
    return tracks or ["Rental", "Delivery"]

def _get_running_timer_task(emp: str) -> str | None:
    row = frappe.db.sql(
        "SELECT tsd.task FROM `tabTimesheet Detail` tsd JOIN `tabTimesheet` ts ON ts.name = tsd.parent WHERE ts.employee = %s AND ts.docstatus = 0 AND tsd.to_time IS NULL ORDER BY tsd.from_time DESC LIMIT 1",
        (emp,),
    )
    return row[0][0] if row else None
