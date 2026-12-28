import json
from datetime import datetime, time, timedelta
import frappe
from frappe.utils import get_datetime, getdate, now_datetime

V09 = ("delivery_start_dt", "delivery_finish_dt", "pickup_start_dt", "pickup_finish_dt")
LEG = ("load_out_datetime", "show_end_datetime", "ready_again_datetime")

def _extract_4(doc):
    meta = frappe.get_meta(doc.doctype)
    if meta.has_field("delivery_start_dt") and doc.get("delivery_start_dt") and doc.get("pickup_start_dt"):
        ds = get_datetime(doc.delivery_start_dt)
        df = get_datetime(doc.get("delivery_finish_dt") or (ds + timedelta(hours=1)))
        ps = get_datetime(doc.pickup_start_dt)
        pf = get_datetime(doc.get("pickup_finish_dt") or (ps + timedelta(hours=1)))
        return ds, df, ps, pf
    if meta.has_field("load_out_datetime") and doc.get("load_out_datetime") and doc.get("show_end_datetime"):
        ds = get_datetime(doc.load_out_datetime)
        df = ds + timedelta(hours=1)
        ps = get_datetime(doc.show_end_datetime)
        pf = get_datetime(doc.get("ready_again_datetime") or (ps + timedelta(hours=1)))
        return ds, df, ps, pf
    return None

def _apply_to_doc(doc, ds, df, ps, pf):
    meta = frappe.get_meta(doc.doctype)
    upd = {}
    if meta.has_field("delivery_start_dt"):
        for k, v in zip(V09, (ds, df, ps, pf)):
            if meta.has_field(k) and get_datetime(doc.get(k)) != v: upd[k] = v
    if meta.has_field("load_out_datetime") and get_datetime(doc.get("load_out_datetime")) != ds:
        upd["load_out_datetime"] = ds
    if meta.has_field("show_end_datetime") and get_datetime(doc.get("show_end_datetime")) != ps:
        upd["show_end_datetime"] = ps
    if meta.has_field("ready_again_datetime") and get_datetime(doc.get("ready_again_datetime")) != pf:
        upd["ready_again_datetime"] = pf
    return upd

def _sync_tasks(rr, skip=None):
    from equipment_rental.project_tasks import ensure_rental_project_and_tasks
    ensure_rental_project_and_tasks(rr)
    return
def _legacy_sync_tasks(rr, skip=None):
    w4 = _extract_4(rr)
    if not w4: return
    ds, df, ps, pf = w4
    lead, cutoff, chk_m = 4.0, time(10, 0), 60
    if frappe.db.exists("DocType", "Scheduler Settings"):
        s = frappe.get_cached_doc("Scheduler Settings")
        lead = float(s.get("prep_lead_hours") or 4.0)
        chk_m = int(s.get("default_checkin_mins") or 60)
        if s.get("prep_cutoff_time"):
            t = str(s.prep_cutoff_time).split(":")
            cutoff = time(int(t[0]), int(t[1]))
    if ds.time() < cutoff:
        d = ds.date() - timedelta(days=1)
        while d.weekday() >= 5: d -= timedelta(days=1)
        p_s, p_f = datetime.combine(d, time(13, 0)), datetime.combine(d, time(16, 30))
    else:
        p_f = ds - timedelta(hours=lead); p_s = p_f - timedelta(hours=2)
    win = {"PREP": (p_s, p_f), "DELIVERY": (ds, df), "PICKUP": (ps, pf), "CHECKIN": (pf + timedelta(minutes=15), pf + timedelta(minutes=15 + chk_m))}
    meta = frappe.get_meta("Task")
    flt = {"rental_reservation": rr.name} if meta.has_field("rental_reservation") else {"project": rr.project}
    for name in frappe.get_all("Task", filters=flt, pluck="name"):
        if name == skip: continue
        t = frappe.get_doc("Task", name)
        if int(t.get("manual_pin") or 0) == 1: continue
        sub = (t.subject or "").upper()
        stg = next((k for k, kw in [("PREP", ("PREP", "PR ")), ("DELIVERY", ("DELIVER", "DLR")), ("PICKUP", ("PICK", "PKU")), ("CHECKIN", ("CHECK", "CI "))] if any(x in sub for x in kw)), None)
        if not stg: continue
        st, en = win[stg]
        for f in ("arrival_start_dt", "hard_start_dt", "scheduled_start_dt"):
            if meta.has_field(f): t.set(f, st)
        for f in ("hard_finish_dt", "scheduled_end_dt"):
            if meta.has_field(f): t.set(f, en)
        t.exp_start_date, t.exp_end_date = getdate(st), getdate(en)
        t.flags.ignore_permissions = True; t.save()

def _sync_so(rr):
    if not rr.sales_order or not frappe.db.exists("Sales Order", rr.sales_order): return
    w4 = _extract_4(rr)
    if not w4: return
    so = frappe.get_doc("Sales Order", rr.sales_order)
    upd = _apply_to_doc(so, *w4)
    if getdate(so.delivery_date) != getdate(w4[0]):
        upd["delivery_date"] = getdate(w4[0])
        frappe.db.sql("UPDATE `tabSales Order Item` SET delivery_date=%s WHERE parent=%s", (upd["delivery_date"], so.name))
    if upd: frappe.db.set_value("Sales Order", so.name, upd, update_modified=True)

def on_so_update(doc, method=None):
    if getattr(frappe.flags, "in_rental_sync", False): return
    rr_name = doc.get("rental_reservation") or frappe.db.get_value("Rental Reservation", {"sales_order": doc.name}, "name")
    w4 = _extract_4(doc)
    if not rr_name or not w4: return
    rr = frappe.get_doc("Rental Reservation", rr_name)
    upd = _apply_to_doc(rr, *w4)
    if not upd: return
    frappe.flags.in_rental_sync = True
    try:
        for k, v in upd.items(): rr.set(k, v)
        rr.flags.ignore_permissions = True; rr.save()
        _sync_tasks(rr)
        frappe.publish_realtime("unified_scheduler_refresh", {"source": "Sales Order", "name": doc.name})
    finally: frappe.flags.in_rental_sync = False

def on_rr_update(doc, method=None):
    if getattr(frappe.flags, "in_rental_sync", False): return
    frappe.flags.in_rental_sync = True
    try:
        _sync_so(doc); _sync_tasks(doc)
        frappe.publish_realtime("unified_scheduler_refresh", {"source": "Rental Reservation", "name": doc.name})
    finally: frappe.flags.in_rental_sync = False

def on_task_update(doc, method=None):
    if getattr(frappe.flags, "in_rental_sync", False): return
    sub = (doc.subject or "").upper()
    stg = "DELIVERY" if ("DELIVER" in sub or "DLR" in sub) else ("PICKUP" if ("PICK" in sub or "PKU" in sub) else None)
    if not stg: return
    rr_name = doc.get("rental_reservation") or (frappe.db.get_value("Rental Reservation", {"project": doc.project}, "name") if doc.project else None)
    ns, ne = doc.get("scheduled_start_dt") or doc.get("arrival_start_dt"), doc.get("scheduled_end_dt") or doc.get("hard_finish_dt")
    if not rr_name or not ns or not ne: return
    ns, ne = get_datetime(ns), get_datetime(ne)
    rr = frappe.get_doc("Rental Reservation", rr_name)
    w4 = _extract_4(rr)
    if not w4: return
    ds, df, ps, pf = w4
    bef = {"ds": str(ds), "df": str(df), "ps": str(ps), "pf": str(pf)}
    if stg == "DELIVERY":
        if ds == ns and df == ne: return
        ds, df = ns, ne
    else:
        if ps == ns and pf == ne: return
        ps, pf = ns, ne
    upd = _apply_to_doc(rr, ds, df, ps, pf)
    if not upd: return
    frappe.flags.in_rental_sync = True
    try:
        for k, v in upd.items(): rr.set(k, v)
        _sync_so(rr)
        rr.flags.ignore_permissions = True; rr.save()
        _sync_tasks(rr, skip=doc.name)
        if frappe.db.exists("DocType", "Schedule Revision Snapshot"):
            s = frappe.get_doc({"doctype": "Schedule Revision Snapshot", "reference_doctype": "Task", "reference_name": doc.name, "source_actor": "Human UI", "approval_state": "Not Required", "before_state": json.dumps(bef), "after_state": json.dumps({"ds": str(ds), "df": str(df), "ps": str(ps), "pf": str(pf)}), "changed_by": frappe.session.user, "changed_at": now_datetime()})
            s.flags.ignore_permissions = True; s.insert()
        frappe.publish_realtime("unified_scheduler_refresh", {"source": "Task", "name": doc.name})
    finally: frappe.flags.in_rental_sync = False
