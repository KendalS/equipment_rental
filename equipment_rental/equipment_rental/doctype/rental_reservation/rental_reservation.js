frappe.ui.form.on("Rental Reservation", {
refresh(frm) {
if (frm.is_new()) return;

// 1. Lock commercial-driven fields when linked to a Sales Order (Pillar 2)
const has_so = Boolean(frm.doc.sales_order);
frm.set_df_property("customer", "read_only", has_so ? 1 : 0);
frm.set_df_property("load_out_datetime", "read_only", has_so ? 1 : 0);
frm.set_df_property("show_end_datetime", "read_only", has_so ? 1 : 0);
frm.fields_dict.items.grid.update_docfield_property("qty", "read_only", has_so ? 1 : 0);

// 2. Context-Driven 1-Tap Quick Print + Complete Print Dropdown
const print_formats = {
pick: "Rental Picking & Prep Sheet",
delivery: "Rental Delivery & Handover Docket",
return: "Rental Return Check-In Sheet",
};

const open_pdf = (format_name) => {
const url = frappe.urllib.get_full_url(
`/api/method/frappe.utils.print_format.download_pdf?doctype=${encodeURIComponent(
frm.doctype
)}&name=${encodeURIComponent(frm.doc.name)}&format=${encodeURIComponent(
format_name
)}&no_letterhead=0`
);
window.open(url, "_blank");
};

let quick_label = __("Quick Print: Pick Sheet");
let quick_format = print_formats.pick;

if (frm.doc.status === "Dispatched") {
quick_label = __("Quick Print: Delivery Docket");
quick_format = print_formats.delivery;
} else if (["Partially Returned", "Returned", "Overdue"].includes(frm.doc.status)) {
quick_label = __("Quick Print: Return Sheet");
quick_format = print_formats.return;
}

frm.add_custom_button(quick_label, () => open_pdf(quick_format));
frm.add_custom_button(__("Picking & Prep Sheet"), () => open_pdf(print_formats.pick), __("Print"));
frm.add_custom_button(__("Delivery / Handover Docket"), () => open_pdf(print_formats.delivery), __("Print"));
frm.add_custom_button(__("Return Check-In Sheet"), () => open_pdf(print_formats.return), __("Print"));

// 3. Stage-Gated Operational Actions & Bright Yellow Acknowledgment Indicator
if (frm.doc.docstatus === 1) {
const needs_ack =
["Confirmed", "Pre-Staged"].includes(frm.doc.status) &&
(frm.doc.ppe_required || frm.doc.delivery_instructions) &&
!frm.doc.instructions_acknowledged_at;

if (needs_ack) {
frm.page.set_indicator(__("{0} ? Ack Required", [frm.doc.status]), "yellow");
frm.add_custom_button(__("Review & Acknowledge Instructions"), () => {
frm.trigger("open_instruction_ack_modal");
}).addClass("btn-warning");
}

if (frm.doc.status === "Confirmed") {
frm.add_custom_button(__("Mark Pre-Staged ?"), () => {
frappe.call({
method: "equipment_rental.api.mark_pre_staged",
args: { reservation_name: frm.doc.name },
callback: () => frm.reload_doc(),
});
}).addClass("btn-primary");
}

if (["Confirmed", "Pre-Staged"].includes(frm.doc.status) && !needs_ack) {
frm.add_custom_button(__("Dispatch Gear"), () => {
frappe.call({
method: "equipment_rental.api.dispatch_reservation",
args: { reservation_name: frm.doc.name },
callback: () => frm.reload_doc(),
});
}).addClass("btn-primary");
}

if (["Dispatched", "Partially Returned", "Overdue"].includes(frm.doc.status)) {
frm.add_custom_button(__("Check-In / Partial Return"), () => {
frm.trigger("open_checkin_dialog");
}).addClass("btn-primary");
}
}
},
});
