frappe.ui.form.on("Rental Reservation", {
  refresh(frm) {
    if (frm.doc.docstatus !== 1) return;
    if (frm.doc.delivery_instructions && !frm.doc.instructions_acknowledged_by) {
      frm.add_custom_button(__("Acknowledge Instructions"), () => {
        frappe.call({ method: "equipment_rental.api.acknowledge_instructions", args: { reservation_name: frm.doc.name }, callback: () => frm.reload_doc() });
      }, __("Rental Actions"));
    }
    if (["Confirmed", "Soft Hold"].includes(frm.doc.status)) {
      frm.add_custom_button(__("Dispatch Equipment"), () => {
        frappe.prompt([{ fieldname: "signed_by", fieldtype: "Data", label: "Client Signed By" }], (v) => {
          frappe.call({ method: "equipment_rental.api.dispatch_reservation", args: { reservation_name: frm.doc.name, client_signed_by: v.signed_by }, callback: () => frm.reload_doc() });
        }, __("Dispatch Equipment"));
      }, __("Rental Actions"));
    }
    if (["Dispatched", "Partially Returned"].includes(frm.doc.status)) {
      frm.add_custom_button(__("Process Return"), () => {
        const lines = (frm.doc.items || []).map(r => ({ item_code: r.item_code, good_qty: r.outstanding_qty, damaged_qty: 0 }));
        frappe.call({ method: "equipment_rental.api.return_reservation", args: { reservation_name: frm.doc.name, return_lines: lines }, callback: () => frm.reload_doc() });
      }, __("Rental Actions"));
    }
    if (["Returned", "Partially Returned"].includes(frm.doc.status)) {
      frm.add_custom_button(__("Generate Settlement Invoice"), () => {
        frappe.call({ method: "equipment_rental.api.generate_settlement_invoice", args: { reservation_name: frm.doc.name }, callback: (r) => {
          if (r.message && r.message.sales_invoice) frappe.set_route("Form", "Sales Invoice", r.message.sales_invoice);
          else frappe.msgprint(r.message.message || "No extra charges.");
        }});
      }, __("Rental Actions"));
    }
  }
});
