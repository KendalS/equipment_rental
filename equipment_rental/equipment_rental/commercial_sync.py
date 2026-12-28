import frappe
from frappe import _
from equipment_rental.availability import get_item_availability

def on_sales_order_submit(doc, method=None):
    has_flag = 'is_rental_item' in set(frappe.db.get_table_columns('Item'))
    items = list(i for i in (doc.items or ()) if not has_flag or frappe.db.get_value('Item', i.item_code, 'is_rental_item'))
    if not items: return
    s_dt = getattr(doc, 'load_out_datetime', None) or getattr(doc, 'rental_start_datetime', None) or f'{doc.delivery_date or doc.transaction_date} 08:00:00'
    e_dt = getattr(doc, 'show_end_datetime', None) or getattr(doc, 'rental_end_datetime', None) or f'{doc.delivery_date or doc.transaction_date} 18:00:00'
    ex = getattr(doc, 'rental_reservation', None) or frappe.db.get_value('Rental Reservation', {'sales_order': doc.name, 'docstatus': ('<', 2)}, 'name')
    for i in items:
        av = get_item_availability(i.item_code, s_dt, e_dt, exclude_reservation=ex)
        if float(i.qty or 0) > av['available']:
            frappe.throw(_('Insufficient fleet for {0}: requested {1}, available {2}').format(i.item_code, i.qty, av['available']))
    res = frappe.get_doc('Rental Reservation', ex) if (ex and frappe.db.exists('Rental Reservation', ex)) else frappe.new_doc('Rental Reservation')
    res.flags.from_sales_order = True
    if res.docstatus == 1: res.flags.ignore_validate_update_after_submit = True
    res.update({'customer': doc.customer, 'sales_order': doc.name, 'load_out_datetime': s_dt, 'show_end_datetime': e_dt})
    if res.is_new() or res.status in ('Draft', 'Quoted'): res.status = 'Confirmed'
    res.set('items', list({'item_code': i.item_code, 'item_name': i.item_name, 'qty': i.qty, 'rate': i.rate, 'amount': i.amount} for i in items))
    for _f in ('event_code', 'delivery_crew_size', 'ppe_required', 'requires_hired_truck', 'transport_mode', 'delivery_instructions'):
        if getattr(doc, _f, None) not in (None, ''):
            setattr(res, _f, getattr(doc, _f))
    res.save(ignore_permissions=True)
    if res.docstatus == 0: res.submit()
    frappe.db.set_value('Sales Order', doc.name, {'rental_reservation': res.name, 'rental_operational_status': res.status})

def on_sales_order_cancel(doc, method=None):
    ex = getattr(doc, 'rental_reservation', None) or frappe.db.get_value('Rental Reservation', {'sales_order': doc.name, 'docstatus': ('<', 2)}, 'name')
    if not ex or not frappe.db.exists('Rental Reservation', ex): return
    res = frappe.get_doc('Rental Reservation', ex)
    if res.status in ('Dispatched', 'Partially Returned', 'Overdue'):
        frappe.throw(_('Cannot cancel Sales Order {0}: reservation {1} is {2}.').format(doc.name, res.name, res.status))
    res.flags.from_sales_order = True
    res.flags.ignore_validate_update_after_submit = True
    res.status = 'Cancelled'
    res.save(ignore_permissions=True)
    frappe.db.set_value('Sales Order', doc.name, 'rental_operational_status', 'Cancelled')

def enforce_so_lock_and_push_status(doc, method=None):
    if getattr(frappe.flags, 'in_rental_sync', False): return
    so = getattr(doc, 'sales_order', None)
    if not so or not frappe.db.exists('Sales Order', so): return
    if not getattr(doc.flags, 'from_sales_order', False) and not doc.is_new() and (prev := doc.get_doc_before_save()):
        if str(prev.load_out_datetime) != str(doc.load_out_datetime) or str(prev.show_end_datetime) != str(doc.show_end_datetime):
            from equipment_rental.sync_3way import _sync_so; _sync_so(doc); return
        if list((r.item_code, float(r.qty or 0)) for r in prev.items) != list((r.item_code, float(r.qty or 0)) for r in doc.items):
            frappe.throw(_('Items/quantities locked to Sales Order {0}.').format(so))
    frappe.db.set_value('Sales Order', so, {'rental_reservation': doc.name, 'rental_operational_status': doc.status})
