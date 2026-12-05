import frappe
from frappe import _
from frappe.utils import now_datetime
from equipment_rental.availability import get_item_availability, _cfg, BLOCKING

def validate_shortage_and_custody(doc, method=None):
    if doc.docstatus == 2 or not doc.load_out_datetime or not doc.show_end_datetime:
        return
    rri_cols = set(frappe.db.get_table_columns("Rental Reservation Item"))
    has_disp, has_dmg = "dispatched_qty" in rri_cols, "damaged_qty" in rri_cols
    tot_disp, tot_ret = 0.0, 0.0

    for idx, r in enumerate(doc.items or [], 1):
        req = float(r.qty or 0)
        src = getattr(r, "fulfillment_source", None) or "Own Fleet"
        sub_q = float(getattr(r, "subhire_qty", 0) or 0)
        av = get_item_availability(r.item_code, doc.load_out_datetime, doc.show_end_datetime, exclude_reservation=doc.name if not doc.is_new() else None)
        shortage = max(req - av["available"], 0.0)
        r.shortage_qty = shortage

        if shortage > 0 and src == "Own Fleet" and doc.status in ("Confirmed", "Pre-Staged", "Dispatched"):
            frappe.throw(_("Row {0} ({1}): Short by {2} unit(s) (Available: {3}). Set Fulfillment Source to 'Sub-Hire' or 'Buffer / Manufacture'.").format(idx, r.item_code, shortage, av["available"]))
        if src == "Sub-Hire":
            if not getattr(r, "subhire_supplier", None):
                frappe.throw(_("Row {0} ({1}): Sub-Hire Supplier is required for 'Sub-Hire'.").format(idx, r.item_code))
            if sub_q <= 0:
                r.subhire_qty = shortage or req
        elif src == "Buffer / Manufacture" and sub_q <= 0 and shortage > 0:
            r.subhire_qty = shortage
        elif src == "Own Fleet":
            r.subhire_qty = 0.0

        ret_q = float(getattr(r, "returned_qty", 0) or 0)
        disp_q = float(getattr(r, "dispatched_qty", 0) or 0) if has_disp else req
        dmg_q = float(getattr(r, "damaged_qty", 0) or 0) if has_dmg else 0.0
        if has_disp and (ret_q + dmg_q) > disp_q:
            frappe.throw(_("Row {0} ({1}): Good + Damaged Qty ({2}) cannot exceed Dispatched Qty ({3}).").format(idx, r.item_code, ret_q + dmg_q, disp_q))
        tot_disp += disp_q
        tot_ret += ret_q

    if doc.status in ("Dispatched", "Partially Returned") and tot_disp > 0 and (tot_ret + sum(float(getattr(x, "damaged_qty", 0) or 0) for x in doc.items)) > 0:
        doc.status = "Returned" if tot_ret >= tot_disp else "Partially Returned"

def guard_fleet_outbound_transfer(doc, method=None):
    """Blocks moving ex-rental items out of Rental Fleet (e.g., to Sale Stock) if future confirmed bookings need them."""
    if getattr(doc, "rental_reservation", None):
        return
    fleet_wh, _unused = _cfg()
    now = now_datetime()
    for it in (doc.items or []):
        if it.s_warehouse == fleet_wh and it.t_warehouse != fleet_wh:
            cur_qty = float(frappe.db.get_value("Bin", {"item_code": it.item_code, "warehouse": fleet_wh}, "actual_qty") or 0.0)
            future_booked = float(frappe.db.sql(f"""
                SELECT COALESCE(SUM(GREATEST((rri.qty - COALESCE(rri.subhire_qty,0)) - COALESCE(rri.returned_qty,0),0)),0)
                FROM `tabRental Reservation Item` rri
                JOIN `tabRental Reservation` rr ON rr.name = rri.parent
                WHERE rri.item_code = %s AND rr.docstatus < 2 AND rr.status IN {BLOCKING} AND rr.show_end_datetime >= %s
            """, (it.item_code, now))[0][0] or 0.0)
            if (cur_qty - float(it.qty or 0)) < future_booked:
                frappe.throw(_("Cannot remove {0} x {1} from {2} (e.g. for ex-rental sale): {3} unit(s) are committed to active/upcoming reservations (current fleet: {4}).").format(it.qty, it.item_code, fleet_wh, future_booked, cur_qty))


def enforce_minimum_crew_size(doc, method=None):
    import re
    raw = str(getattr(doc, 'delivery_crew_size', '') or '')
    m = re.search(r'\d+', raw)
    cur = int(m.group(0)) if m else 0
    req = cur
    cols = set(frappe.db.get_table_columns('Item'))
    for r in (doc.items or []):
        if not r.item_code: continue
        min_c = int(frappe.db.get_value('Item', r.item_code, 'minimum_crew_required') or 0) if 'minimum_crew_required' in cols else 0
        if min_c <= 0 and 'requires_two_person_lift' in cols and frappe.db.get_value('Item', r.item_code, 'requires_two_person_lift'):
            min_c = 2
        if min_c > req: req = min_c
    if req > cur:
        doc.delivery_crew_size = f"{req} Person{'s' if req != 1 else ''}"
