frappe.pages['fleet-availability-heatmap'].on_page_load = function(wrapper) {
    const page = frappe.ui.make_app_page({ parent: wrapper, title: 'Fleet Availability Heatmap', single_column: true });
    page.main.html(`
        <style>
            .hm-toolbar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; padding:12px 16px; background:var(--fg-color); border:1px solid var(--border-color); border-radius:8px; margin-bottom:14px; }
            .hm-legend { display:flex; gap:14px; align-items:center; font-size:12px; margin-left:auto; flex-wrap:wrap; }
            .hm-dot { display:inline-block; width:12px; height:12px; border-radius:3px; margin-right:5px; vertical-align:middle; }
            .hm-wrap { overflow-x:auto; border:1px solid var(--border-color); border-radius:8px; background:var(--fg-color); }
            .hm-table { width:100%; border-collapse:separate; border-spacing:0; font-size:12px; }
            .hm-table th, .hm-table td { border-bottom:1px solid var(--border-color); border-right:1px solid var(--border-color); padding:6px 8px; text-align:center; white-space:nowrap; }
            .hm-table th { background:var(--subtle-fg); font-weight:600; position:sticky; top:0; z-index:2; }
            .hm-sticky-col { position:sticky; left:0; z-index:3; background:var(--fg-color); text-align:left !important; min-width:240px; max-width:280px; border-right:2px solid var(--border-color) !important; }
            .hm-table th.hm-sticky-col { z-index:4; background:var(--subtle-fg); }
            .hm-wknd { background-color: rgba(59, 130, 246, 0.06) !important; }
            .hm-cell { cursor:pointer; font-weight:600; min-width:58px; }
            .hm-cell:hover { filter:brightness(0.93); outline:2px solid #2563eb; outline-offset:-2px; }
            .hm-green { background:#dcfce7; color:#166534; }
            .hm-amber { background:#fef3c7; color:#92400e; }
            .hm-turn { background:#ffedd5; color:#9a3412; border-bottom:2px dashed #ea580c !important; }
            .hm-red { background:#fee2e2; color:#991b1b; }
            .hm-zero-fleet { background:#f3f4f6; color:#6b7280; }
            .hm-item-title { font-weight:600; color:var(--text-color); overflow:hidden; text-overflow:ellipsis; }
            .hm-item-sub { font-size:11px; color:var(--text-muted); }
        </style>
        <div class="hm-toolbar">
            <div class="btn-group">
                <button class="btn btn-default btn-sm" id="hm-prev">&laquo; 7d</button>
                <button class="btn btn-default btn-sm" id="hm-today">Today</button>
                <button class="btn btn-default btn-sm" id="hm-next">7d &raquo;</button>
            </div>
            <input type="date" class="form-control input-sm" id="hm-start" style="width:145px;">
            <select class="form-control input-sm" id="hm-days" style="width:110px;">
                <option value="14" selected>14 Days</option><option value="21">21 Days</option><option value="30">30 Days</option>
            </select>
            <input type="text" class="form-control input-sm" id="hm-search" placeholder="Filter equipment..." style="width:190px;">
            <label style="margin:0; font-size:12px; cursor:pointer; display:flex; align-items:center; gap:5px;">
                <input type="checkbox" id="hm-booked-only"> Booked Only
            </label>
            <div class="hm-legend">
                <span><i class="hm-dot hm-green"></i>Available</span>
                <span><i class="hm-dot hm-amber"></i>Tight (&le;30%)</span>
                <span><i class="hm-dot hm-turn"></i>Turnaround</span>
                <span><i class="hm-dot hm-red"></i>Full</span>
            </div>
        </div>
        <div class="hm-wrap" id="hm-container"><div style="padding:30px; text-align:center; color:var(--text-muted);">Loading...</div></div>
    `);

    const $start = page.main.find('#hm-start'), $days = page.main.find('#hm-days'), $search = page.main.find('#hm-search'), $bookedOnly = page.main.find('#hm-booked-only');
    $start.val(frappe.datetime.get_today());

    function load_heatmap() {
        frappe.call({
            method: 'equipment_rental.page.fleet_availability_heatmap.fleet_availability_heatmap.get_heatmap_data',
            args: { start_date: $start.val(), days: $days.val(), search: $search.val(), booked_only: $bookedOnly.is(':checked') ? 1 : 0 },
            callback: r => { if (r.message) render_table(r.message); }
        });
    }

    function render_table(data) {
        const dates = data.dates ||, rows = data.rows ||, dayNames = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
        if (!rows.length) {
            page.main.find('#hm-container').html('<div style="padding:30px; text-align:center; color:var(--text-muted);">No rental equipment items found matching your filter.</div>');
            return;
        }
        let thead = '<tr><th class="hm-sticky-col">Equipment / Fleet</th>';
        dates.forEach(d => {
            const dow = frappe.datetime.str_to_obj(d).getDay();
            thead += `<th class="${(dow===0||dow===6)?'hm-wknd':''}">${dayNames[dow]}<br>${frappe.datetime.str_to_user(d).slice(0,5)}</th>`;
        });
        thead += '</tr>';

        let tbody = '';
        rows.forEach((row, rIdx) => {
            const qBadge = row.quarantine > 0 ? `<span class="badge badge-warning" style="margin-left:6px;font-size:10px;">${row.quarantine} Maint</span>` : '';
            tbody += `<tr><td class="hm-sticky-col"><div class="hm-item-title">${frappe.utils.escape_html(row.item_name||row.item_code)}${qBadge}</div><div class="hm-item-sub">${frappe.utils.escape_html(row.item_code)} &bull; Fleet: <b>${row.total_fleet}</b></div></td>`;
            row.cells.forEach((c, cIdx) => {
                let cls = 'hm-green';
                if (c.total <= 0 && c.booked <= 0) cls = 'hm-zero-fleet';
                else if (c.free <= 0) cls = 'hm-red';
                else if (c.in_turnaround) cls = 'hm-turn';
                else if ((c.free / c.total) <= 0.3) cls = 'hm-amber';
                const tip = c.bookings.length ? c.bookings.map(b => `${b.name} (${b.customer}: ${b.qty})`).join(' | ') : `Available: ${c.free} of ${c.total}`;
                tbody += `<td class="hm-cell ${cls}" data-r="${rIdx}" data-c="${cIdx}" title="${frappe.utils.escape_html(tip)}">${c.free}/${c.total}</td>`;
            });
            tbody += '</tr>';
        });
        page.main.find('#hm-container').html(`<table class="hm-table"><thead>${thead}</thead><tbody>${tbody}</tbody></table>`);
        page.main.find('.hm-cell').on('click', function() { show_cell_dialog(rows[$(this).data('r')], rows[$(this).data('r')].cells[$(this).data('c')]); });
    }

    function show_cell_dialog(row, cell) {
        let html = `<div style="margin-bottom:12px;"><b>${frappe.utils.escape_html(row.item_name||row.item_code)}</b> (${frappe.utils.escape_html(row.item_code)})<br>Date: <b>${frappe.datetime.str_to_user(cell.date)}</b> &mdash; Available: <b>${cell.free}</b> / Fleet: <b>${cell.total}</b> (Booked: <b>${cell.booked}</b>)</div>`;
        if (cell.bookings && cell.bookings.length) {
            html += `<table class="table table-bordered table-condensed" style="font-size:12px;"><thead><tr><th>Reservation</th><th>Customer</th><th>Status</th><th>Qty</th><th>Blocked Window</th></tr></thead><tbody>`;
            cell.bookings.forEach(b => {
                html += `<tr><td><a href="/desk/rental-reservation/${encodeURIComponent(b.name)}"><b>${b.name}</b></a></td><td>${frappe.utils.escape_html(b.customer||'')}</td><td>${frappe.utils.escape_html(b.status)}</td><td><b>${b.qty}</b></td><td>${b.load_out} &rarr; ${b.ready_again}</td></tr>`;
            });
            html += '</tbody></table>';
        } else {
            html += `<p class="text-muted">No reservations blocking this equipment on ${frappe.datetime.str_to_user(cell.date)}.</p>`;
        }
        const d = new frappe.ui.Dialog({
            title: 'Equipment Availability Details',
            fields: [{ fieldtype: 'HTML', fieldname: 'details', options: html }],
            primary_action_label: '+ New Reservation',
            primary_action: () => { d.hide(); frappe.new_doc('Rental Reservation', { load_out_datetime: cell.date + ' 09:00:00', show_end_datetime: cell.date + ' 17:00:00' }); }
        });
        d.show();
    }

    page.main.find('#hm-prev').on('click', () => { $start.val(frappe.datetime.add_days($start.val(), -7)); load_heatmap(); });
    page.main.find('#hm-next').on('click', () => { $start.val(frappe.datetime.add_days($start.val(), 7)); load_heatmap(); });
    page.main.find('#hm-today').on('click', () => { $start.val(frappe.datetime.get_today()); load_heatmap(); });
    $start.on('change', load_heatmap); $days.on('change', load_heatmap); $bookedOnly.on('change', load_heatmap);
    let timer = null;
    $search.on('input', () => { clearTimeout(timer); timer = setTimeout(load_heatmap, 250); });
    page.set_primary_action('New Reservation', () => frappe.new_doc('Rental Reservation'), 'add');
    page.set_secondary_action('Refresh', load_heatmap);
    load_heatmap();
};
