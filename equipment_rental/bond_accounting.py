import frappe
from frappe import _
from frappe.utils import flt, nowdate, get_datetime

def _accounts(company):
    liab = frappe.db.get_single_value("Rental Settings", "security_bond_liability_account") if frappe.db.exists("DocType", "Rental Settings") else None
    inc = frappe.db.get_single_value("Rental Settings", "bond_forfeiture_income_account") if frappe.db.exists("DocType", "Rental Settings") else None
    bank = frappe.db.get_value("Company", company, "default_bank_account") or frappe.db.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0}, "name")
    return liab, inc, bank

def sync_bond_and_risk_flags(doc, method=None):
    amt = flt(getattr(doc, "security_bond_amount", 0))
    if amt > 0 and (getattr(doc, "bond_status", None) in (None, "", "Not Required")):
        doc.bond_status = "Pending"
    elif amt <= 0 and getattr(doc, "bond_status", None) == "Pending":
        doc.bond_status = "Not Required"

    # Auto-flag Customer for future bond if returned damaged or late
    if doc.status in ("Partially Returned", "Returned") and doc.customer:
        has_dmg = any(flt(getattr(r, "damaged_qty", 0)) > 0 for r in (doc.items or []))
        is_late = False
        if doc.show_end_datetime and getattr(doc, "actual_return_datetime", None):
            is_late = get_datetime(doc.actual_return_datetime) > get_datetime(doc.show_end_datetime)
        if has_dmg or is_late:
            reason = f"Auto-flagged from {doc.name}: " + ("Damaged return" if has_dmg else "Late return")
            frappe.db.set_value("Customer", doc.customer, {"require_security_bond": 1, "bond_risk_reason": reason})

@frappe.whitelist()
def collect_security_bond(reservation_name):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    amt = flt(doc.security_bond_amount)
    if amt <= 0:
        frappe.throw(_("Set a Security Bond Amount greater than 0 first."))
    if doc.bond_status == "Held":
        frappe.throw(_("Security bond is already marked Held."))
    comp = getattr(doc, "company", None) or frappe.defaults.get_global_default("company") or frappe.get_all("Company", limit=1, pluck="name")[0]
    liab, _, bank = _accounts(comp)
    if not liab or not bank:
        frappe.throw(_("Configure Security Bond Liability Account in Rental Settings and Default Bank Account in Company."))
    je = frappe.get_doc({
        "doctype": "Journal Entry",
        "voucher_type": "Journal Entry",
        "company": comp,
        "posting_date": nowdate(),
        "user_remark": f"Security Bond Held (0% GST / BAS Excluded) for {doc.name} - {doc.customer}",
        "accounts": [
            {"account": bank, "debit_in_account_currency": amt},
            {"account": liab, "credit_in_account_currency": amt, "party_type": "Customer", "party": doc.customer}
        ]
    })
    je.insert(ignore_permissions=True)
    je.submit()
    frappe.db.set_value("Rental Reservation", doc.name, {"bond_status": "Held", "bond_journal_entry": je.name})
    doc.add_comment("Info", f"Collected Security Bond <b>${amt:,.2f}</b> (0% GST Liability) via <b>{je.name}</b>.")
    return je.name

@frappe.whitelist()
def settle_security_bond(reservation_name, retained_amount=0, reason=""):
    doc = frappe.get_doc("Rental Reservation", reservation_name)
    held = flt(doc.security_bond_amount)
    retained = flt(retained_amount)
    if doc.bond_status != "Held":
        frappe.throw(_("Bond must be in 'Held' status to settle."))
    if retained < 0 or retained > held:
        frappe.throw(_("Retained amount must be between $0 and ${0:,.2f}.").format(held))
    refund = held - retained
    comp = getattr(doc, "company", None) or frappe.defaults.get_global_default("company") or frappe.get_all("Company", limit=1, pluck="name")[0]
    liab, inc, bank = _accounts(comp)
    rows = [{"account": liab, "debit_in_account_currency": held, "party_type": "Customer", "party": doc.customer}]
    if refund > 0:
        rows.append({"account": bank, "credit_in_account_currency": refund})
    if retained > 0:
        if not inc:
            frappe.throw(_("Configure Bond Forfeiture Income Account in Rental Settings."))
        rows.append({"account": inc, "credit_in_account_currency": retained})
    je = frappe.get_doc({
        "doctype": "Journal Entry",
        "voucher_type": "Journal Entry",
        "company": comp,
        "posting_date": nowdate(),
        "user_remark": f"Security Bond Settlement for {doc.name}: Refunded ${refund:,.2f}, Retained ${retained:,.2f} ({reason})",
        "accounts": rows
    })
    je.insert(ignore_permissions=True)
    je.submit()
    new_status = "Refunded" if retained == 0 else ("Forfeited" if refund == 0 else "Partially Forfeited")
    frappe.db.set_value("Rental Reservation", doc.name, {"bond_status": new_status, "bond_retained_amount": retained})
    doc.add_comment("Info", f"Settled Security Bond via <b>{je.name}</b>: Refunded <b>${refund:,.2f}</b>, Retained <b>${retained:,.2f}</b>.")
    return je.name
@frappe.whitelist()
def evaluate_bond_recommendation(customer=None, items=None, fulfillment_type=None, channel="desk"):
    """Channel-aware ('desk' | 'web' | 'mcp') bond evaluator reading plain-English policy from Rental Settings."""
    import json
    from frappe.utils import flt
    if isinstance(items, str):
        items = json.loads(items or "[]")
    items = items or []
    ch = (channel or "desk").lower().strip()

    reasons, risk_score, item_bond_sum = [], 0.0, 0.0
    flagged, prior_hires = 0, 0

    if customer and frappe.db.exists("Customer", customer):
        flagged, risk_note = frappe.db.get_value("Customer", customer, ["require_security_bond", "bond_risk_reason"]) or (0, "")
        if flagged:
            risk_score += 2.5
            reasons.append(risk_note or "Customer flagged from prior late/damaged hire")
        prior_hires = frappe.db.count("Rental Reservation", {
            "customer": customer, "status": ["in", ["Returned", "Partially Returned", "Dispatched"]], "docstatus": ["<", 2]
        })
        if prior_hires == 0:
            risk_score += 1.0
            reasons.append("First-time rental customer (0 completed hires)")
    else:
        risk_score += 1.5
        reasons.append("New / guest customer")

    for row in items:
        code = row.get("item_code") if isinstance(row, dict) else getattr(row, "item_code", None)
        qty = flt((row.get("qty") if isinstance(row, dict) else getattr(row, "qty", 0)) or 0)
        if code and qty > 0:
            ib = flt(frappe.db.get_value("Item", code, "default_security_bond") or 0)
            if ib > 0:
                item_bond_sum += ib * qty
                reasons.append(f"{int(qty) if qty.is_integer() else qty}x {code} (${ib:,.0f}/unit bond guide)")

    if item_bond_sum > 0:
        risk_score += 1.0
    if (fulfillment_type or "").upper() == "DELIVERY":
        risk_score += 0.5

    suggested = item_bond_sum if item_bond_sum > 0 else (250.0 if risk_score >= 2.0 else 0.0)
    risk_level = "High" if risk_score >= 2.5 else ("Medium" if risk_score >= 1.5 else "Low")
    policy_text = frappe.db.get_single_value("Rental Settings", "bond_policy_instructions") if frappe.db.exists("DocType", "Rental Settings") else ""

    # Channel execution rules:
    # - 'web': Upfront assessment -> auto-apply when risk triggers fire
    # - 'mcp': Known trade gateway -> $0 unless customer explicitly flagged
    # - 'desk': Sales advisory -> $0 default, human salesperson clicks to apply
    if ch == "web":
        auto_apply = suggested > 0 and (bool(flagged) or prior_hires == 0 or item_bond_sum > 0)
    elif ch == "mcp":
        auto_apply = bool(flagged) and suggested > 0
        if not flagged:
            suggested = 0.0
    else:
        auto_apply = False

    return {
        "channel": ch,
        "suggested_bond": round(suggested, 2),
        "auto_apply": auto_apply,
        "applied_bond": round(suggested, 2) if auto_apply else 0.0,
        "risk_level": risk_level,
        "reasons": reasons,
        "policy_guidance": policy_text or ""
    }
