frappe.listview_settings["Rental Reservation"] = {
has_indicator_for_draft: 1,
	add_fields: ["status", "ppe_required", "delivery_instructions", "instructions_acknowledged_at"],
formatters: {
		fulfillment_type(val) { return (val || "").replace(/&amp;/g, "&"); },
	},
	get_indicator(doc) {
const needs_ack =
["Confirmed", "Pre-Staged"].includes(doc.status) &&
(doc.ppe_required || doc.delivery_instructions) &&
!doc.instructions_acknowledged_at;

if (needs_ack) {
return [
__("{0} (Ack Required)", [doc.status]),
"yellow",
`status,=,${doc.status}|instructions_acknowledged_at,is,not set`,
];
}

const status_colors = {
Draft: "gray",
Quoted: "orange",
Confirmed: "blue",
"Pre-Staged": "green",
Dispatched: "purple",
"Partially Returned": "orange",
Returned: "green",
Overdue: "red",
Cancelled: "gray",
Expired: "gray",
};

return [__(doc.status), status_colors[doc.status] || "gray", `status,=,${doc.status}`];
},
};
