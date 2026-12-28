frappe.pages["rental-workbench"].on_page_load = function (wrapper) {
const page = frappe.ui.make_app_page({ parent: wrapper, title: "Rental & Delivery Workbench", single_column: true });
const state = { workbench: "My Workbenches", employee: null, employee_name: null };

page.set_secondary_action("Switch User / PIN", () => {
const d = new frappe.ui.Dialog({
title: "Switch Operator (4-Digit PIN)",
fields: [{ label: "4-Digit PIN", fieldname: "pin", fieldtype: "Password", reqd: 1 }],
primary_action_label: "Switch",
primary_action(vals) {
frappe.call({
method: "equipment_rental.api.workbench.verify_kiosk_pin",
args: { pin: vals.pin },
callback(r) {
if (r.message) { state.employee = r.message.employee; state.employee_name = r.message.employee_name; d.hide(); refresh(); }
},
});
},
});
d.show();
});

const $root = $(`<div class="rw-container" style="padding:12px 0;"></div>`).appendTo(page.body);

function refresh() {
frappe.call({
method: "equipment_rental.api.workbench.get_workbench_queue",
args: { workbench: state.workbench, employee: state.employee },
callback(r) { if (r.message) render(r.message); },
});
}

function render(data) {
state.employee = data.employee;
state.employee_name = data.employee_name;

let alertHtml = "";
if (data.changeover_alert) {
const c = data.changeover_alert;
const isDue = c.severity === "due_now";
const bg = isDue ? "#b91c1c" : "#d97706";
const label = isDue ? `CHANGEOVER DUE NOW: ${frappe.utils.escape_html(c.task.subject)}` : `UPCOMING CHANGEOVER IN ${c.mins_to_start} MIN: ${frappe.utils.escape_html(c.task.subject)}`;
alertHtml = `<div style="background:${bg};color:#fff;padding:14px 16px;border-radius:8px;margin-bottom:12px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;"><strong style="font-size:15px;">? ${label}</strong><button class="btn btn-default btn-sm rw-switch" data-task="${c.task.name}" style="font-weight:700;">? Pause Current & Start Prep</button></div>`;
}

let lookaheadHtml = "";
if (data.lookahead_4h && data.lookahead_4h.length) {
const items = data.lookahead_4h.map((t) => `<span style="background:#fef3c7;color:#92400e;padding:4px 8px;border-radius:6px;font-size:12px;font-weight:600;">In ${t.mins_to_start}m: ${frappe.utils.escape_html(t.subject)} (${t.expected_time}h)</span>`).join(" ");
lookaheadHtml = `<div style="background:#fffbeb;border:1px solid #fcd34d;padding:10px 12px;border-radius:8px;margin-bottom:12px;"><div style="font-size:11px;font-weight:700;color:#92400e;margin-bottom:6px;">UPCOMING NEXT 4 WORKING HOURS (PLAN YOUR BATCH)</div><div style="display:flex;gap:8px;flex-wrap:wrap;">${items}</div></div>`;
}

const tabs = ["My Workbenches", "Rental", "Delivery"].map((tab) => `<button class="btn ${state.workbench === tab ? "btn-primary" : "btn-default"} btn-sm rw-tab" data-tab="${tab}">${tab}</button>`).join(" ");

const cards = (data.tasks || []).map((t) => {
const isRunning = data.active_task === t.name;
const border = isRunning ? "2px solid #16a34a" : "1px solid #d1d5db";
const badgeColor = t.workbench_track === "Delivery" ? "#2563eb" : "#0d9488";
const actionBtn = t.unpaid_lock
? `<span class="badge" style="background:#dc2626;color:#fff;padding:6px 10px;">?? UNPAID &lt;48H ? DO NOT LOAD</span>`
: isRunning
? `<button class="btn btn-default btn-sm rw-pause">? Pause</button> <button class="btn btn-success btn-sm rw-complete" data-task="${t.name}">? Complete</button>`
: `<button class="btn btn-primary btn-sm rw-switch" data-task="${t.name}">? Start Timer</button>`;

return `<div style="border:${border};border-radius:8px;padding:12px 14px;margin-bottom:10px;background:#fff;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;"><div><span style="background:${badgeColor};color:#fff;font-size:11px;font-weight:700;padding:2px 7px;border-radius:4px;">${t.workbench_track}</span>${t.pre_staged ? `<span style="background:#dcfce7;color:#166534;font-size:11px;font-weight:700;padding:2px 7px;border-radius:4px;margin-left:4px;">? Pre-Staged</span>` : ""}<div style="font-weight:700;font-size:14px;margin-top:4px;">${frappe.utils.escape_html(t.subject)}</div><div style="font-size:12px;color:#6b7280;">Window: ${t.scheduled_start_dt || ""} ? ${t.scheduled_end_dt || ""} ? Est: ${t.expected_time}h</div></div><div style="display:flex;gap:8px;align-items:center;">${actionBtn}</div></div>`;
}).join("");

$root.html(`<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:8px;"><div><strong>Operator:</strong> ${frappe.utils.escape_html(state.employee_name || "")}</div><div style="display:flex;gap:6px;">${tabs}</div></div>${alertHtml}${lookaheadHtml}${cards || `<div class="text-muted" style="padding:24px;text-align:center;">No open tasks in ${state.workbench}.</div>`}`);

$root.find(".rw-tab").on("click", function () { state.workbench = $(this).data("tab"); refresh(); });
$root.find(".rw-switch").on("click", function () { frappe.call({ method: "equipment_rental.api.workbench.switch_timer", args: { target_task: $(this).data("task"), employee: state.employee }, callback: refresh }); });
$root.find(".rw-pause").on("click", function () { frappe.call({ method: "equipment_rental.api.workbench.switch_timer", args: { target_task: null, employee: state.employee }, callback: refresh }); });
$root.find(".rw-complete").on("click", function () { frappe.call({ method: "equipment_rental.api.workbench.complete_workbench_task", args: { task_name: $(this).data("task"), employee: state.employee, mark_pre_staged: 1 }, callback: refresh }); });
}

refresh();
setInterval(refresh, 60000);
};
