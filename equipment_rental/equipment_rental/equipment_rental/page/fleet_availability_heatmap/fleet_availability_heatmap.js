frappe.pages['fleet-availability-heatmap'].on_page_load = function(wrapper) {
    const page = frappe.ui.make_app_page({ parent: wrapper, title: 'Fleet Availability Heatmap', single_column: true });
    page.set_primary_action(__('New Reservation'), () => frappe.new_doc('Rental Reservation'), 'add');
    if (!document.getElementById('gh-heatmap-css')) {
        $('head').append(`<style id="gh-heatmap-css">
            .gh-wrap { padding: 16px 20px; }
            .gh-card { background:var(--fg-color); border:1px solid var(--border-color); border-radius:10px; padding:20px 24px; max-width:980px; margin:0 auto; }
            .gh-top { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:14px; }
            .gh-ctrls { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
            .gh-sub { font-size:12px; color:var(--text-muted); margin-bottom:8px; display:flex; justify-content:space-between; align-items:center; }
            .gh-grid-scroll { overflow-x:auto; padding-bottom:4px; }
            .gh-foot { display:flex; justify-content:space-between; align-items:center; margin-top:8px; padding-bottom:14px; border-bottom:1px solid var(--border-color); font-size:12px; color:var(--text-muted); }
            .gh-scale { display:inline-flex; align-items:center; gap:4px; }
            .gh-scale i { display:inline-block; width:11px; height:11px; border-radius:2px; border:1px solid rgba(15,23,42,.08); }
            .gh-key-box { margin-top:14px; }
            .gh-key-hdr { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }
            .gh-key-title { font-size:12px; font-weight:600; color:var(--text-color); }
            .gh-key-list { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
            .gh-key-item { display:inline-flex; align-items:center; gap:6px; height:30px; padding:0 10px; margin:0 !important; border:1px solid var(--border-color); border-radius:6px; font-size:12px; font-weight:normal; cursor:pointer; background:var(--subtle-fg); user-select:none; }
            .gh-key-swatch { display:inline-block; width:10px; height:10px; border-radius:2px; flex-shrink:0; }
            .gh-tip { position:fixed; display:none; background:#1f2937; color:#fff; padding:7px 10px; border-radius:6px; font-size:11px; pointer-events:none; z-index:9999; line-height:1.4; }
            .gh-detail { margin-top:16px; border-top:1px solid var(--border-color); padding-top:12px; display:none; }
        </style>`);
    }
    page.main.html(`
        <div class="gh-wrap"><div class="gh-card">
            <div class="gh-top">
                <div class="gh-ctrls">
                    <select id="gh-year" class="form-control input-sm" style="width:92px;">
                        <option value="2025">2025</option>
                        <option value="2026" selected>2026</option>
                        <option value="2027">2027</option>
                    </select>
                    <select id="gh-status" class="form-control input-sm" style="width:140px;">
                        <option value="ALL" selected>All Statuses</option>
                        <option value="ACTIVE">Confirmed &amp; Out</option>
                        <option value="QUOTED">Quoted Only</option>
                    </select>
                </div>
                <span style="font-size:12px; color:var(--text-muted);">Hover a square for utilization &bull; Click for bookings</span>
            </div>
            <div class="gh-sub">
                <span id="gh-summary">Loading fleet schedule...</span>
                <span id="gh-cap-badge" style="font-weight:600; color:var(--text-color);"></span>
            </div>
            <div class="gh-grid-scroll" id="gh-grid"></div>
            <div class="gh-foot">
                <span>Colour shows the busiest item that day. Darker shade means more of its stock is booked. Click for all bookings.</span>
                <span class="gh-scale">0% <i style="background:#ebedf0;"></i><i style="background:#cbd5e1;"></i><i style="background:#94a3b8;"></i><i style="background:#475569;"></i><i style="background:#0f172a;"></i> 100%</span>
            </div>
            <div class="gh-key-box">
                <div class="gh-key-hdr">
                    <span class="gh-key-title">Rental Equipment Filter</span>
                    <div style="display:flex; gap:6px;">
                        <button class="btn btn-xs btn-default" id="gh-sel-all">Select All</button>
                        <button class="btn btn-xs btn-default" id="gh-clr-all">Clear All</button>
                    </div>
                </div>
                <div class="gh-key-list" id="gh-key"></div>
            </div>
            <div class="gh-detail" id="gh-detail"></div>
        </div></div>
        <div class="gh-tip" id="gh-tip"></div>
    `);
    let rawData = { items: [], bookings: [] };
    let enabled_items = {};
    const COLORS = ['#ea580c', '#2563eb', '#16a34a', '#9333ea', '#0891b2', '#dc2626', '#d97706', '#4f46e5'];

    function hexToRgba(hex, alpha) {
        const h = (hex || '#4f46e5').replace('#', '');
        const r = parseInt(h.substring(0, 2), 16) || 79, g = parseInt(h.substring(2, 4), 16) || 70, b = parseInt(h.substring(4, 6), 16) || 229;
        return `rgba(${r},${g},${b},${alpha})`;
    }

    function loadData() {
        const yr = parseInt(page.main.find('#gh-year').val(), 10) || 2026;
        frappe.call({
            method: 'equipment_rental.api.get_fleet_heatmap_data',
            args: { year: yr },
            callback(r) {
                rawData = r.message || { items: [], bookings: [] };
                (rawData.items || []).forEach((it, idx) => {
                    it.heatmap_color = it.heatmap_color || COLORS[idx % COLORS.length];
                    if (enabled_items[it.name] === undefined) enabled_items[it.name] = true;
                });
                renderKey();
                renderGrid();
            }
        });
    }

    function renderKey() {
        const $k = page.main.find('#gh-key').empty();
        (rawData.items || []).forEach(it => {
            $k.append(`<label class="gh-key-item"><input type="checkbox" data-item="${frappe.utils.escape_html(it.name)}" ${enabled_items[it.name] ? 'checked' : ''} style="margin:0;"><span class="gh-key-swatch" style="background:${frappe.utils.escape_html(it.heatmap_color)};"></span><span><b>${frappe.utils.escape_html(it.item_name || it.name)}</b> (${it.fleet_qty})</span></label>`);
        });
    }

    function renderGrid() {
        const yr = parseInt(page.main.find('#gh-year').val(), 10) || 2026;
        const stFilter = page.main.find('#gh-status').val() || 'ALL';
        const selItems = (rawData.items || []).filter(it => enabled_items[it.name]);
        const selSet = new Set(selItems.map(it => it.name));
        const itemByCode = Object.fromEntries((rawData.items || []).map(it => [it.name, it]));
        const totalCap = selItems.reduce((s, it) => s + (parseFloat(it.fleet_qty) || 0), 0);
        page.main.find('#gh-cap-badge').text(`Active Fleet Capacity: ${totalCap} units`);

        const filteredBookings = (rawData.bookings || []).filter(b => {
            if (stFilter === 'QUOTED' && b.status !== 'Quoted') return false;
            if (stFilter === 'ACTIVE' && b.status === 'Quoted') return false;
            return (b.items || []).some(bi => selSet.has(bi.item_code));
        });

        const dayMap = {};
        let activeDaysCount = 0;
        const start = new Date(yr, 0, 1), end = new Date(yr, 11, 31);
        for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
            const ds = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
            const qtyByItem = {};
            const dayBookings = [];
            let totalBooked = 0;
            filteredBookings.forEach(b => {
                if (ds >= b.start_date && ds <= b.end_date) {
                    let matched = false;
                    (b.items || []).forEach(bi => {
                        if (!selSet.has(bi.item_code)) return;
                        matched = true;
                        const q = parseFloat(bi.qty) || 0;
                        qtyByItem[bi.item_code] = (qtyByItem[bi.item_code] || 0) + q;
                        totalBooked += q;
                    });
                    if (matched) dayBookings.push(b);
                }
            });
            if (totalBooked > 0) {
                activeDaysCount++;
                let topRatio = 0, topItem = null;
                const breakdown = [];
                Object.entries(qtyByItem).forEach(([code, q]) => {
                    const it = itemByCode[code] || { item_name: code, fleet_qty: 1 };
                    const cap = Math.max(1, parseFloat(it.fleet_qty) || 1);
                    const ratio = q / cap;
                    if (ratio >= topRatio) { topRatio = ratio; topItem = it; }
                    breakdown.push(`${it.item_name || code}: ${q}/${cap} (${Math.round(ratio * 100)}%)`);
                });
                const alpha = Math.min(1.0, Math.max(0.20, 0.16 + topRatio * 0.84));
                dayMap[ds] = { booked: totalBooked, bookings: dayBookings, breakdown, topName: topItem ? (topItem.item_name || topItem.name) : '', fill: hexToRgba((topItem && topItem.heatmap_color) || '#4f46e5', alpha), pct: Math.round(topRatio * 100) };
            }
        }
        page.main.find('#gh-summary').html(`<b>${activeDaysCount}</b> active rental days across selected equipment`);

        const cell = 13, gap = 3, step = cell + gap, leftPad = 30, topPad = 20;
        const firstDow = start.getDay();
        const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
        let svg = `<svg width="${leftPad + 54 * step}" height="${topPad + 7 * step}" style="display:block;">`;
        ['Mon', 'Wed', 'Fri'].forEach((lbl, idx) => {
            const row = idx * 2 + 1;
            svg += `<text x="0" y="${topPad + row * step + 10}" fill="#64748b" font-size="10">${lbl}</text>`;
        });
        let lastMonth = -1;
        for (let d = new Date(start), dayIdx = 0; d <= end; d.setDate(d.getDate() + 1), dayIdx++) {
            const col = Math.floor((firstDow + dayIdx) / 7), row = d.getDay();
            const x = leftPad + col * step, y = topPad + row * step;
            if (d.getMonth() !== lastMonth && row <= 2) {
                lastMonth = d.getMonth();
                svg += `<text x="${x}" y="12" fill="#64748b" font-size="10" font-weight="600">${months[lastMonth]}</text>`;
            }
            const ds = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
            const fill = dayMap[ds] ? dayMap[ds].fill : '#ebedf0';
            svg += `<rect class="gh-cell" data-date="${ds}" x="${x}" y="${y}" width="${cell}" height="${cell}" rx="2" fill="${fill}" style="cursor:pointer;"></rect>`;
        }
        svg += '</svg>';
        page.main.find('#gh-grid').html(svg);

        const $tip = page.main.find('#gh-tip');
        page.main.find('.gh-cell').on('mousemove', function(e) {
            const ds = $(this).data('date'), info = dayMap[ds];
            $tip.css({ left: e.clientX + 12, top: e.clientY + 12 }).html(info ? `<b>${frappe.datetime.str_to_user(ds)}</b><br>Peak item booked: ${info.pct}% (${info.booked} units total)<br>${(info.breakdown || []).join('<br>')}` : `<b>${frappe.datetime.str_to_user(ds)}</b><br>0 / ${totalCap} booked`).show();
        }).on('mouseleave', () => $tip.hide()).on('click', function() {
            const ds = $(this).data('date'), info = dayMap[ds], $det = page.main.find('#gh-detail');
            if (!info || !info.bookings.length) { $det.hide(); return; }
            const rows = info.bookings.map(b => `<div style="padding:6px 0;border-bottom:1px solid var(--border-color);display:flex;justify-content:space-between;align-items:center;"><div><a href="/app/rental-reservation/${b.name}"><b>${b.name}</b></a> &middot; ${frappe.utils.escape_html(b.customer)} <span class="badge">${b.status}</span><div style="font-size:11px;color:var(--text-muted);">${(b.items || []).map(i => `${i.qty}x ${i.item_name || i.item_code}`).join(', ')}</div></div><span style="font-size:11px;">${frappe.datetime.str_to_user(b.start_date)} &rarr; ${frappe.datetime.str_to_user(b.end_date)}</span></div>`).join('');
            $det.show().html(`<div style="font-weight:600;margin-bottom:6px;">Bookings on ${frappe.datetime.str_to_user(ds)}</div>${rows}`);
        });
    }

    page.main.on('change', '#gh-year, #gh-status', () => { page.main.find('#gh-detail').hide(); renderGrid(); });
    page.main.on('change', '#gh-key input[type="checkbox"]', function() { enabled_items[$(this).data('item')] = this.checked; renderGrid(); });
    page.main.on('click', '#gh-sel-all', () => { (rawData.items || []).forEach(it => enabled_items[it.name] = true); renderKey(); renderGrid(); });
    page.main.on('click', '#gh-clr-all', () => { (rawData.items || []).forEach(it => enabled_items[it.name] = false); renderKey(); renderGrid(); });
    loadData();
};