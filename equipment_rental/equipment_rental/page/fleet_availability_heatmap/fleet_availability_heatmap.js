frappe.pages['fleet-availability-heatmap'].on_page_load = function(wrapper) {
    const page = frappe.ui.make_app_page({ parent: wrapper, title: 'Fleet Utilization Heatmap', single_column: true });
    let payload = null, enabled_items = {};

    page.main.html(`
        <style>
            .gh-card { background:var(--fg-color); border:1px solid var(--border-color); border-radius:10px; padding:20px 24px; max-width:980px; margin:0 auto; }
            .gh-top { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; margin-bottom:12px; }
            .gh-top-left { display:flex; gap:8px; align-items:center; }
            .gh-sub { font-size:12px; color:var(--text-muted); margin-bottom:8px; display:flex; justify-content:space-between; align-items:center; }
            .gh-grid-wrap { overflow-x:auto; padding:8px 0; }
            .gh-foot { display:flex; justify-content:space-between; align-items:center; margin-top:8px; padding-bottom:14px; border-bottom:1px solid var(--border-color); font-size:12px; color:var(--text-muted); }
            .gh-scale { display:flex; align-items:center; gap:4px; }
            .gh-sq { width:11px; height:11px; border-radius:2px; display:inline-block; }
            .gh-key-section { margin-top:14px; }
            .gh-key-header { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; margin-bottom:10px; }
            .gh-key-title { font-size:12px; font-weight:600; color:var(--text-color); }
            .gh-key { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
            .gh-key-item { display:inline-flex; align-items:center; gap:6px; height:30px; padding:0 10px; margin:0 !important; border:1px solid var(--border-color); border-radius:6px; font-size:12px; font-weight:normal; cursor:pointer; background:var(--subtle-fg); user-select:none; }
            .gh-key-swatch { width:12px; height:12px; border-radius:3px; display:inline-block; flex-shrink:0; }
            .gh-tip { position:fixed; display:none; background:#1f2937; color:#fff; padding:7px 10px; border-radius:6px; font-size:11px; pointer-events:none; z-index:9999; line-height:1.4; }
        </style>
        <div class="gh-card">
            <div class="gh-top">
                <div class="gh-top-left">
                    <select class="form-control input-sm" id="gh-year" style="width:125px; height:30px;">
                        <option value="2026" selected>2026</option>
                        <option value="2027">2027</option>
                        <option value="">Rolling 12m</option>
                    </select>
                    <select class="form-control input-sm" id="gh-status" style="width:145px; height:30px;">
                        <option value="ALL" selected>All Statuses</option>
                        <option value="CONFIRMED">Confirmed / Out</option>
                        <option value="HOLD">Draft / Soft Hold</option>
                    </select>
                </div>
                <span style="font-size:12px; color:var(--text-muted);">Hover a square for utilization &bull; Click for bookings</span>
            </div>
            <div class="gh-sub">
                <span id="gh-summary">Loading...</span>
                <span id="gh-cap"></span>
            </div>
            <div class="gh-grid-wrap" id="gh-grid"></div>
            <div class="gh-foot">
                <span>Color intensity reflects daily booked % of active fleet capacity</span>
                <div class="gh-scale">
                    <span>0%</span>
                    <span class="gh-sq" style="background:#ebedf0;"></span>
                    <span class="gh-sq" style="background:rgba(110,87,209,0.28);"></span>
                    <span class="gh-sq" style="background:rgba(110,87,209,0.52);"></span>
                    <span class="gh-sq" style="background:rgba(110,87,209,0.76);"></span>
                    <span class="gh-sq" style="background:rgba(110,87,209,1.0);"></span>
                    <span>100%</span>
                </div>
            </div>
            <div class="gh-key-section">
                <div class="gh-key-header">
                    <span class="gh-key-title">Rental Equipment Filter</span>
                    <div class="btn-group btn-group-xs">
                        <button class="btn btn-default" id="gh-all">Select All</button>
                        <button class="btn btn-default" id="gh-none">Clear All</button>
                    </div>
                </div>
                <div class="gh-key" id="gh-key"></div>
            </div>
        </div>
        <div class="gh-tip" id="gh-tip"></div>`);

    const $year = page.main.find('#gh-year'), $tip = page.main.find('#gh-tip');
    function hexToRgba(hex, alpha) {
        const clean = (hex || '#6e57d1').replace('#', '');
        const n = parseInt(clean.length === 3 ? clean.split('').map(c => c + c).join('') : clean, 16);
        return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha.toFixed(2)})`;
    }

    function load() {
        frappe.call({
            method: 'equipment_rental.equipment_rental.page.fleet_availability_heatmap.fleet_availability_heatmap.get_year_heatmap',
            args: { year: $year.val() || null },
            callback: r => {
                if (!r.message) return;
                payload = r.message;
                payload.items.forEach(it => { if (enabled_items[it.name] === undefined) enabled_items[it.name] = true; });
                render_key(); render_grid();
            }
        });
    }

    function render_key() {
        const $k = page.main.find('#gh-key').empty();
        if (!payload.items || !payload.items.length) { $k.html('<span class="text-muted">No rental items found.</span>'); return; }
        payload.items.forEach(it => {
            $k.append(`<label class="gh-key-item"><input type="checkbox" data-item="${frappe.utils.escape_html(it.name)}" ${enabled_items[it.name]?'checked':''} style="margin:0;"><span class="gh-key-swatch" style="background:${frappe.utils.escape_html(it.heatmap_color)};"></span><span><b>${frappe.utils.escape_html(it.item_name||it.name)}</b> (${it.fleet_qty})</span></label>`);
        });
    }

    function render_grid() {
        if (!payload) return;
        const activeItems = (payload.items || new Array()).filter(it => enabled_items[it.name]);
        const itemMap = {}; let totalCap = 0;
        activeItems.forEach(it => { itemMap[it.name] = it; totalCap += (it.fleet_qty || 0); });
        page.main.find('#gh-cap').html(`Active Fleet Capacity: <b>${totalCap}</b> units`);

        const stFilter = page.main.find('#gh-status').val();
        const activeBookings = (payload.bookings || new Array()).filter(b => {
            if (!enabled_items[b.item_code]) return false;
            if (stFilter === 'CONFIRMED') return ['Confirmed', 'Dispatched', 'Partially Returned'].includes(b.status);
            if (stFilter === 'HOLD') return ['Draft', 'Soft Hold'].includes(b.status);
            return true;
        });
        const start = frappe.datetime.str_to_obj(payload.start), end = frappe.datetime.str_to_obj(payload.end);
        const gridStart = new Date(start);
        gridStart.setDate(gridStart.getDate() - ((gridStart.getDay() + 6) % 7));

        const dayMap = {}; let activeDaysCount = 0;
        for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
            const ds = frappe.datetime.obj_to_str(d);
            const dayBookings = activeBookings.filter(b => b.start_date <= ds && b.end_date >= ds);
            if (dayBookings.length) {
                activeDaysCount++;
                const byItem = {}; let totalBooked = 0;
                dayBookings.forEach(b => { totalBooked += b.qty; byItem[b.item_code] = (byItem[b.item_code] || 0) + b.qty; });
                let topItem = activeItems, topRatio = 0;
                Object.keys(byItem).forEach(ic => {
                    const it = itemMap[ic], ratio = it && it.fleet_qty > 0 ? (byItem[ic] / it.fleet_qty) : 0.4;
                    if (ratio >= topRatio) { topRatio = ratio; topItem = it; }
                });
                const overallRatio = totalCap > 0 ? Math.min(1, totalBooked / totalCap) : 0.35;
                const alpha = Math.min(1.0, Math.max(0.24, 0.16 + overallRatio * 0.84));
                dayMap[ds] = { booked: totalBooked, bookings: dayBookings, fill: topItem ? hexToRgba(topItem.heatmap_color, alpha) : '#ebedf0', pct: Math.round(overallRatio * 100) };
            }
        }
        page.main.find('#gh-summary').html(`<b>${activeDaysCount}</b> active rental days across selected equipment`);

        const cell = 13, gap = 3, step = cell + gap, leftPad = 32, topPad = 20;
        const months = new Array('JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC');
        let rects = '', monthLabels = '', lastMonth = -1, weekIdx = 0;
        for (let cur = new Date(gridStart); cur <= end; weekIdx++) {
            const m = cur.getMonth();
            if (m !== lastMonth && cur >= start) { monthLabels += `<text x="${leftPad + weekIdx * step}" y="12" font-size="10" fill="var(--text-muted)">${months[m]}</text>`; lastMonth = m; }
            for (let row = 0; row < 7; row++) {
                const d = new Date(cur); d.setDate(d.getDate() + row);
                if (d >= start && d <= end) {
                    const ds = frappe.datetime.obj_to_str(d), info = dayMap[ds];
                    rects += `<rect class="gh-day" data-date="${ds}" x="${leftPad + weekIdx * step}" y="${topPad + row * step}" width="${cell}" height="${cell}" rx="2" fill="${info ? info.fill : '#ebedf0'}" style="cursor:pointer;"></rect>`;
                }
            }
            cur.setDate(cur.getDate() + 7);
        }
        const dayLabels = `<text x="0" y="${topPad+10}" font-size="10" fill="var(--text-muted)">Mon</text><text x="0" y="${topPad+2*step+10}" font-size="10" fill="var(--text-muted)">Wed</text><text x="0" y="${topPad+4*step+10}" font-size="10" fill="var(--text-muted)">Fri</text>`;
        page.main.find('#gh-grid').html(`<svg width="${leftPad + weekIdx * step + 10}" height="${topPad + 7 * step + 6}">${monthLabels}${dayLabels}${rects}</svg>`);
        page.main.data('dayMap', dayMap); page.main.data('totalCap', totalCap);
    }

    page.main.on('change', '#gh-key input[type="checkbox"]', function() { enabled_items[$(this).data('item')] = $(this).is(':checked'); render_grid(); });
    page.main.on('mouseenter', '.gh-day', function(e) {
        const ds = $(this).attr('data-date'), info = (page.main.data('dayMap') || {})[ds], cap = page.main.data('totalCap') || 0;
        $tip.html(info ? `<b>${frappe.datetime.str_to_user(ds)}</b><br>Booked: ${info.booked} / ${cap} (${info.pct}%)` : `<b>${frappe.datetime.str_to_user(ds)}</b><br>0 / ${cap} booked`).show();
    }).on('mousemove', '.gh-day', e => $tip.css({ left: (e.clientX + 12) + 'px', top: (e.clientY + 12) + 'px' })).on('mouseleave', '.gh-day', () => $tip.hide());

    page.main.on('click', '.gh-day', function() {
        const ds = $(this).attr('data-date'), info = (page.main.data('dayMap') || {})[ds], cap = page.main.data('totalCap') || 0, booked = info ? info.booked : 0;
        let html = `<p>Date: <b>${frappe.datetime.str_to_user(ds)}</b> &mdash; Booked: <b>${booked}</b> / Fleet: <b>${cap}</b> (Available: <b>${cap - booked}</b>)</p>`;
        if (info && info.bookings && info.bookings.length) {
            html += `<table class="table table-bordered table-condensed" style="font-size:12px;"><thead><tr><th>Reservation</th><th>Customer</th><th>Item</th><th>Qty</th><th>Window</th></tr></thead><tbody>`;
            info.bookings.forEach(b => { html += `<tr><td><a href="/desk/rental-reservation/${encodeURIComponent(b.name)}"><b>${b.name}</b></a></td><td>${frappe.utils.escape_html(b.customer)}</td><td>${frappe.utils.escape_html(b.item_code)}</td><td><b>${b.qty}</b></td><td>${b.load_out} &rarr; ${b.ready_again}</td></tr>`; });
            html += '</tbody></table>';
        } else { html += '<p class="text-muted">No reservations scheduled on this date.</p>'; }
        const d = new frappe.ui.Dialog({ title: 'Fleet Demand on ' + frappe.datetime.str_to_user(ds), fields: [{ fieldtype: 'HTML', fieldname: 'h', options: html }], primary_action_label: '+ New Reservation', primary_action: () => { d.hide(); frappe.new_doc('Rental Reservation', { load_out_datetime: ds + ' 09:00:00', show_end_datetime: ds + ' 17:00:00' }); } });
        d.show();
    });

    page.main.on('click', '#gh-all', () => { (payload.items || new Array()).forEach(it => enabled_items[it.name] = true); render_key(); render_grid(); });
    page.main.on('click', '#gh-none', () => { (payload.items || new Array()).forEach(it => enabled_items[it.name] = false); render_key(); render_grid(); });
    page.main.on('change', '#gh-status', render_grid);
    $year.on('change', load);
    page.set_primary_action('New Reservation', () => frappe.new_doc('Rental Reservation'), 'add');
    load();
};
