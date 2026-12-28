import re, frappe
from datetime import datetime, timedelta
from frappe.utils import flt, getdate, get_datetime, get_time, now_datetime

def _compute_item_mins(res_doc):
    prep_m = inst_m = rec_m = chk_m = 0.0
    for row in (res_doc.items or []):
        qty = flt(row.qty)
        if not row.item_code or qty <= 0: continue
        v = frappe.db.get_value("Item", row.item_code, ["prep_mins_per_unit","install_mins","recovery_mins","checkin_mins_per_unit"], as_dict=True) or {}
        prep_m += qty * flt(v.get("prep_mins_per_unit")); inst_m += qty * flt(v.get("install_mins"))
        rec_m += qty * flt(v.get("recovery_mins")); chk_m += qty * flt(v.get("checkin_mins_per_unit"))
    return round(prep_m, 1), round(inst_m, 1), round(rec_m, 1), round(chk_m, 1)

def _sub_work_hrs(anchor, hrs, ot, ct):
    rem, cur = flt(hrs), anchor
    while rem > 0.001:
        do, dc = datetime.combine(cur.date(), ot), datetime.combine(cur.date(), ct)
        if cur > dc: cur = dc
        elif cur <= do:
            pd = cur.date() - timedelta(days=1)
            while pd.weekday() >= 5: pd -= timedelta(days=1)
            cur = datetime.combine(pd, ct); continue
        av = (cur - do).total_seconds() / 3600.0
        if av >= rem: return cur - timedelta(hours=rem)
        rem -= av
        pd = cur.date() - timedelta(days=1)
        while pd.weekday() >= 5: pd -= timedelta(days=1)
        cur = datetime.combine(pd, ct)
    return cur

def _next_work_shift(anchor, ot, ct):
    cur = anchor
    while True:
        if cur.weekday() == 6:
            cur = datetime.combine(cur.date() + timedelta(days=1), ot)
            continue
        do, dc = datetime.combine(cur.date(), ot), datetime.combine(cur.date(), ct)
        if cur < do:
            return do
        if cur >= dc:
            cur = datetime.combine(cur.date() + timedelta(days=1), ot)
            continue
        return cur

def ensure_rental_project_and_tasks(doc, method=None):
    if doc.docstatus == 2 or doc.status not in ("Quoted","Confirmed","Pre-Staged","Dispatched","Partially Returned","Overdue"): return
    comp = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
    pn = getattr(doc, "project", None)
    if not pn or not frappe.db.exists("Project", pn):
        p = frappe.get_doc({"doctype":"Project","project_name":f"{doc.name} - {doc.customer}"[:140],"company":comp,"customer":doc.customer,"sales_order":getattr(doc,"sales_order",None)})
        p.insert(ignore_permissions=True); pn = p.name
        frappe.db.set_value("Rental Reservation", doc.name, "project", pn, update_modified=False); doc.project = pn
    pm, im, rm, cm = _compute_item_mins(doc)
    ph, ch = round(max(pm/60.0,0.5),2), round(max(cm/60.0,0.5),2)
    dh = round(max(flt(getattr(doc,"delivery_round_trip_hrs",0) or 2.0),0.5),2)
    kh = round(max(flt(getattr(doc,"pickup_round_trip_hrs",0) or 2.0),0.5),2)
    st = frappe.get_single("Rental Settings") if frappe.db.exists("DocType","Rental Settings") else frappe._dict()
    buf, ot, ct = flt(st.get("prep_ready_buffer_hours") or 2.0), get_time(st.get("workshop_open_time") or "07:30:00"), get_time(st.get("workshop_close_time") or "16:00:00")
    lo = get_datetime(doc.load_out_datetime) if doc.load_out_datetime else now_datetime()
    se = get_datetime(doc.show_end_datetime) if doc.show_end_datetime else (lo + timedelta(hours=4))
    if se < lo: se = lo + timedelta(hours=2)
    ft = doc.fulfillment_type or "Delivery & Pickup"
    out_d = ft in ("Delivery & Pickup","Delivery Only (Customer Return)")
    in_d = ft in ("Delivery & Pickup","Customer Pickup (Collection)","Customer Pickup (Monart Collection)")
    ds = lo - timedelta(hours=dh / 2.0); de = lo + timedelta(hours=dh / 2.0)
    pe = _sub_work_hrs(ds if out_d else lo, buf, ot, ct)
    ps = _sub_work_hrs(pe, ph, ot, ct)
    recovery_hrs = round(rm / 60.0, 2)
    pickup_hrs = round(kh + recovery_hrs, 2)
    ks, ke = se, (se + timedelta(hours=pickup_hrs)) if in_d else se
    cs = _next_work_shift(ke, ot, ct); ce = cs + timedelta(hours=ch)
    specs = [("PREP", f"[PREP] {doc.name} - {doc.customer}", ph, ps, pe)]
    if out_d:
        specs.append(("DELIVERY-1", f"[DELIVERY 1/2] {doc.name} - {doc.customer} (30m Pack · 30m Drive -> Arr {lo.strftime('%I:%M %p').lstrip('0')} · 1h Unload/Ret · Truck 1)", dh, ds, de))
        specs.append(("DELIVERY-2", f"[DELIVERY 2/2] {doc.name} - {doc.customer} (30m Pack · 30m Drive -> Arr {lo.strftime('%I:%M %p').lstrip('0')} · 1h Unload/Ret · Truck 1)", dh, ds, de))
        if getattr(doc, "include_site_install", 0) and im > 0:
            ih = round(im / 60.0, 2)
            specs.append(("INSTALL", f"[INSTALL] {doc.name} - {doc.customer}", ih, de, de + timedelta(hours=ih)))
    if in_d:
        specs.append(("PICKUP-1", f"[PICKUP 1/2] {doc.name} - {doc.customer} (Truck 1)", round(kh + recovery_hrs, 2), ks, ke))
        specs.append(("PICKUP-2", f"[PICKUP 2/2] {doc.name} - {doc.customer} (Truck 1)", kh, ks, ke))
    specs.append(("CHECK-IN", f"[CHECK-IN] {doc.name} - {doc.customer}", ch, cs, ce))
    frappe.db.set_value("Project", pn, {"expected_start_date":min(getdate(ps),getdate(cs)),"expected_end_date":max(getdate(pe),getdate(ce))}, update_modified=False)
    ex = {}
    for r in frappe.get_all("Task", filters={"project":pn,"status":["not in",["Cancelled"]]}, fields=["name","subject","status","manual_pin"]):
        m = re.match(r"^\[(?:TENTATIVE\s+)?([A-Z-]+)(?:\s+(\d)/\d)?\]", (r.subject or "").upper())
        if m: ex[f"{m.group(1)}-{m.group(2)}" if m.group(2) else m.group(1)] = r
    act = set()
    for code, subj, hrs, sdt, edt in specs:
        if doc.status == "Quoted" and not subj.startswith("[TENTATIVE "):
            subj = "[TENTATIVE " + subj[1:]
        act.add(code)
        tst = "Completed" if (code=="PREP" and doc.status in ("Pre-Staged","Dispatched","Partially Returned","Returned","Checked-In","Closed")) else "Open"
        if code in ex:
            td = frappe.get_doc("Task", ex[code].name)
            td.subject, td.rental_reservation, td.work_stream, td.expected_time, td.budgeted_hours = subj[:140], doc.name, "Rent", hrs, hrs
            if not getattr(td, "manual_pin", 0): td.scheduled_start_dt, td.scheduled_end_dt, td.exp_start_date, td.exp_end_date = sdt, edt, sdt, edt
            if tst == "Completed" and td.status != "Completed": td.status = "Completed"
            td.save(ignore_permissions=True)
        else:
            frappe.get_doc({"doctype":"Task","subject":subj[:140],"project":pn,"rental_reservation":doc.name,"work_stream":"Rent","status":tst,"expected_time":hrs,"budgeted_hours":hrs,"scheduled_start_dt":sdt,"scheduled_end_dt":edt,"exp_start_date":sdt,"exp_end_date":edt}).insert(ignore_permissions=True)
    for c, r in ex.items():
        if c not in act and r.status not in ("Completed","Cancelled"): frappe.db.set_value("Task", r.name, "status", "Cancelled")

def on_task_status_change(doc, method=None):
    if doc.status != "Completed": return
    rn = getattr(doc,"rental_reservation",None) or (frappe.db.get_value("Rental Reservation",{"project":doc.project,"docstatus":1},"name") if doc.project else None)
    if not rn: return
    res = frappe.get_doc("Rental Reservation", rn); s = (doc.subject or "").upper(); ns = None
    if s.startswith("[PREP]") and res.status == "Confirmed": ns = "Pre-Staged"
    elif s.startswith("[CHECK-IN]") and res.status in ("Checked-In","Dispatched","Partially Returned","Overdue") and sum(flt(r.outstanding_qty) for r in (res.items or [])) <= 0: ns = "Closed"
    if ns:
        frappe.db.set_value("Rental Reservation", res.name, "status", ns, update_modified=True)
        if getattr(res,"sales_order",None) and frappe.db.exists("Sales Order", res.sales_order): frappe.db.set_value("Sales Order", res.sales_order, "rental_operational_status", ns, update_modified=False)

@frappe.whitelist()
def get_reservation_task_badges(reservation_name):
    res = frappe.get_doc("Rental Reservation", reservation_name); pm, im, rm, cm = _compute_item_mins(res); done = set()
    flt_d = {"project": res.project} if getattr(res,"project",None) else {"rental_reservation": res.name}
    for t in frappe.get_all("Task", filters=flt_d, fields=["subject","status"]):
        if t.status == "Completed":
            for tag in ("PREP","INSTALL","CHECK-IN"):
                if (t.subject or "").upper().startswith(f"[{tag}]"): done.add(tag)
            if (t.subject or "").upper().startswith("[PICKUP 1/2]"): done.add("RECOVERY")
    return {"prep":{"mins":pm,"done":"PREP" in done},"install":{"mins":im,"done":"INSTALL" in done,"visible":bool(getattr(res,"include_site_install",0) and im>0)},"recovery":{"mins":rm,"done":"RECOVERY" in done,"visible":rm>0},"checkin":{"mins":cm,"done":"CHECK-IN" in done}}


def sync_task_to_rental_reservation(doc, method=None):
    if frappe.flags.in_rental_sync or not getattr(doc, "rental_reservation", None):
        return
    if not doc.scheduled_start_dt or not frappe.db.exists("Rental Reservation", doc.rental_reservation):
        return
    subj = doc.subject or ""
    if "[DELIVERY" not in subj and "[PICKUP" not in subj:
        return
    frappe.flags.in_rental_sync = True
    try:
        rr = frappe.get_doc("Rental Reservation", doc.rental_reservation)
        start = get_datetime(doc.scheduled_start_dt)
        if "[DELIVERY" in subj:
            duration = flt(getattr(doc, "expected_time", 0))
            if not duration and doc.scheduled_end_dt:
                duration = (
                    get_datetime(doc.scheduled_end_dt) - start
                ).total_seconds() / 3600.0
            new_dt = start + timedelta(hours=duration / 2.0)
            field = "load_out_datetime"
        else:
            new_dt = start
            field = "show_end_datetime"
        if str(rr.get(field) or "")[:16] != str(new_dt)[:16]:
            rr.set(field, new_dt)
            if rr.project and frappe.db.exists("Project", rr.project):
                p_end = frappe.db.get_value("Project", rr.project, "expected_end_date")
                if not p_end or str(new_dt.date()) > str(p_end):
                    frappe.db.set_value("Project", rr.project, "expected_end_date", new_dt.date(), update_modified=False)
            rr.save(ignore_permissions=True)
            # Keep paired 1/2 & 2/2 crew tasks aligned
            prefix = "[DELIVERY" if "[DELIVERY" in subj else "[PICKUP"
            for peer in frappe.get_all("Task", filters={"rental_reservation": rr.name, "subject": ["like", f"{prefix}%"], "name": ["!=", doc.name]}, pluck="name"):
                frappe.db.set_value("Task", peer, {
                    "scheduled_start_dt": doc.scheduled_start_dt,
                    "scheduled_end_dt": doc.scheduled_end_dt,
                    "exp_start_date": str(doc.scheduled_start_dt)[:10],
                    "exp_end_date": str(doc.scheduled_end_dt or doc.scheduled_start_dt)[:10],
                }, update_modified=False)
    finally:
        frappe.flags.in_rental_sync = False

def expand_project_dates_for_rental(doc, method=None):
    if getattr(doc, "project", None) and frappe.db.exists("Project", doc.project):
        dates = [str(d)[:10] for d in (doc.load_out_datetime, doc.show_end_datetime) if d]
        if dates:
            p = frappe.db.get_value("Project", doc.project, ["expected_start_date", "expected_end_date"], as_dict=True)
            upd = {}
            if not p.expected_start_date or min(dates) < str(p.expected_start_date):
                upd["expected_start_date"] = min(dates)
            if not p.expected_end_date or max(dates) > str(p.expected_end_date):
                upd["expected_end_date"] = max(dates)
            if upd:
                frappe.db.set_value("Project", doc.project, upd, update_modified=False)
