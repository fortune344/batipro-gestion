(function () {
  const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function fmtFcfa(v) {
    return Math.round(Number(v || 0)).toLocaleString('fr-FR').replace(/\s/g, '\u202f') + '\u00a0FCFA';
  }
  function fmtCompact(v) {
    const n = Number(v || 0);
    if (n >= 1000000) return (n / 1000000).toFixed(1).replace('.', ',') + '\u00a0M';
    if (n >= 1000) return Math.round(n / 1000) + '\u00a0k';
    return String(Math.round(n));
  }
  function svgEl(tag, attrs, text) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    if (text != null) el.textContent = text;
    return el;
  }

  // 1. Évolution des ventes — SVG sur mesure Latérite (période précédente en fantôme, ligne de moyenne, tooltip survol/toucher)
  function renderSalesChart() {
    const host = document.getElementById('salesChartHost');
    const dataEl = document.getElementById('sales-series-data');
    if (!host || !dataEl) return;

    let payload;
    try { payload = JSON.parse(dataEl.textContent); } catch (_) { return; }
    const days = payload.days || [];
    const avg = Number(payload.avg || 0);
    if (!days.length) return;

    const W = 680, H = 264;
    const pad = { top: 20, right: 16, bottom: 32, left: 52 };
    const cw = W - pad.left - pad.right;
    const ch = H - pad.top - pad.bottom;

    const maxVal = Math.max(
      100000,
      avg * 1.25,
      ...days.map(d => Math.max(Number(d.amount || 0), Number(d.prev_amount || 0)))
    );
    const niceMax = (() => {
      const mag = Math.pow(10, Math.floor(Math.log10(maxVal)));
      const norm = maxVal / mag;
      const step = norm <= 1.2 ? 1.2 : norm <= 1.5 ? 1.5 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 4 ? 4 : norm <= 5 ? 5 : norm <= 8 ? 8 : 10;
      return step * mag;
    })();

    const yOf = (v) => pad.top + ch - (Math.max(0, v) / niceMax) * ch;
    const slotW = cw / days.length;
    const barW = Math.min(22, slotW * 0.48);
    const ghostW = Math.min(22, slotW * 0.48);

    host.innerHTML = '';
    const svg = svgEl('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'w-full h-full overflow-visible select-none',
      role: 'img',
      'aria-label': 'Évolution des ventes sur 14 jours avec période précédente et moyenne'
    });

    // Gridlines + Y axis
    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const val = (niceMax / ticks) * i;
      const y = yOf(val);
      svg.appendChild(svgEl('line', {
        x1: pad.left, y1: y, x2: W - pad.right, y2: y,
        stroke: i === 0 ? '#D8CCBA' : '#EBE2D4',
        'stroke-width': i === 0 ? 1.2 : 1
      }));
      const lbl = svgEl('text', {
        x: pad.left - 8, y: y + 4,
        'text-anchor': 'end',
        fill: '#6B6258',
        'font-size': 11,
        'font-family': 'JetBrains Mono, ui-monospace, monospace'
      }, fmtCompact(val));
      svg.appendChild(lbl);
    }

    // Tooltip container
    const tip = document.createElement('div');
    tip.className = 'laterite-chart-tooltip pointer-events-none opacity-0 transition-opacity duration-150';
    tip.setAttribute('role', 'status');
    host.appendChild(tip);

    // Bars group
    const barsGroup = svgEl('g');
    const barRefs = [];

    days.forEach((d, idx) => {
      const cx = pad.left + idx * slotW + slotW / 2;
      const g = svgEl('g', {
        class: 'cursor-pointer focus:outline-none',
        tabindex: '0',
        'data-day-idx': idx,
        'aria-label': d.full_date + ' : ' + fmtFcfa(d.amount) + ' (' + d.count + ' facture' + (d.count > 1 ? 's' : '') + ')'
      });

      // Hit zone
      const hit = svgEl('rect', {
        x: pad.left + idx * slotW, y: pad.top,
        width: slotW, height: ch + pad.bottom,
        fill: 'transparent'
      });
      g.appendChild(hit);

      // Subtle hover column band
      const colHighlight = svgEl('rect', {
        x: pad.left + idx * slotW + 2, y: pad.top,
        width: Math.max(0, slotW - 4), height: ch,
        rx: 6, fill: '#16233E', opacity: 0
      });
      g.appendChild(colHighlight);

      // Previous period ghost bar (shifted slightly left)
      const prevAmt = Number(d.prev_amount || 0);
      if (prevAmt > 0) {
        const py = yOf(prevAmt);
        const ph = Math.max(2, pad.top + ch - py);
        g.appendChild(svgEl('rect', {
          x: cx - ghostW * 0.62, y: py,
          width: ghostW * 0.72, height: ph,
          rx: 3,
          fill: '#16233E',
          opacity: 0.14
        }));
      }

      // Current period bar (Latérite)
      const amt = Number(d.amount || 0);
      const by = amt > 0 ? yOf(amt) : pad.top + ch - 2;
      const bh = amt > 0 ? Math.max(3, pad.top + ch - by) : 2;
      const bar = svgEl('rect', {
        x: cx - barW / 2, y: reducedMotion ? by : pad.top + ch,
        width: barW, height: reducedMotion ? bh : 0,
        rx: 4,
        fill: amt > 0 ? '#A63E20' : '#E3D7C6',
        class: 'transition-colors duration-150'
      });
      g.appendChild(bar);

      if (!reducedMotion) {
        setTimeout(() => {
          bar.style.transition = 'y 380ms cubic-bezier(0.22,1,0.36,1), height 380ms cubic-bezier(0.22,1,0.36,1), fill 150ms ease';
          bar.setAttribute('y', String(by));
          bar.setAttribute('height', String(bh));
        }, 30 + idx * 18);
      }

      // X axis label (show every day on desktop, readable spacing)
      const xLbl = svgEl('text', {
        x: cx, y: H - 10,
        'text-anchor': 'middle',
        fill: '#6B6258',
        'font-size': 10.5,
        'font-family': 'Plus Jakarta Sans, system-ui, sans-serif'
      }, d.label);
      g.appendChild(xLbl);

      barRefs.push({ g, bar, colHighlight, d, cx, by });
      barsGroup.appendChild(g);
    });
    svg.appendChild(barsGroup);

    // Average line (Ocre dashed)
    if (avg > 0) {
      const ay = yOf(avg);
      svg.appendChild(svgEl('line', {
        x1: pad.left, y1: ay, x2: W - pad.right, y2: ay,
        stroke: '#C88A2E',
        'stroke-width': 1.5,
        'stroke-dasharray': '5 4'
      }));
      const avgText = 'Moy. ' + fmtCompact(avg);
      const pillW = Math.max(66, avgText.length * 6.8 + 14);
      const pillX = W - pad.right - pillW;
      svg.appendChild(svgEl('rect', {
        x: pillX, y: Math.max(pad.top, ay - 21),
        width: pillW, height: 18, rx: 9,
        fill: '#F7EBD5', stroke: '#C88A2E', 'stroke-width': 1
      }));
      svg.appendChild(svgEl('text', {
        x: pillX + pillW / 2, y: Math.max(pad.top + 12, ay - 9),
        'text-anchor': 'middle',
        fill: '#7A5111',
        'font-size': 10,
        'font-weight': 700,
        'font-family': 'JetBrains Mono, ui-monospace, monospace'
      }, avgText));
    }

    host.appendChild(svg);

    let activeIdx = -1;
    function showTip(idx) {
      barRefs.forEach((b, i) => {
        const isMe = i === idx;
        b.colHighlight.setAttribute('opacity', isMe ? '0.055' : '0');
        b.bar.setAttribute('fill', isMe ? '#16233E' : (Number(b.d.amount) > 0 ? '#A63E20' : '#E3D7C6'));
      });
      activeIdx = idx;
      const item = barRefs[idx];
      const d = item.d;
      const cntLbl = d.count === 0 ? 'Aucune facture validée' : (d.count + ' facture' + (d.count > 1 ? 's' : '') + ' validée' + (d.count > 1 ? 's' : ''));
      const prevLine = Number(d.prev_amount) > 0
        ? '<div class="text-[11px] text-[#C1CDE0] mt-1 pt-1 border-t border-white/15">J-14 (' + d.prev_date + ') : ' + fmtFcfa(d.prev_amount) + '</div>'
        : '';
      tip.innerHTML =
        '<div class="text-[11px] font-semibold text-[#E8C07A]">' + d.full_date + '</div>' +
        '<div class="font-display text-sm font-bold text-[#FAF6EF] tabular-nums mt-0.5">' + fmtFcfa(d.amount) + '</div>' +
        '<div class="text-[11px] text-[#DCE4F0]">' + cntLbl + '</div>' +
        prevLine;

      const hostRect = host.getBoundingClientRect();
      const pctX = item.cx / W;
      const leftPx = Math.min(Math.max(pctX * hostRect.width, 92), Math.max(92, hostRect.width - 92));
      const rawTop = (item.by / H) * hostRect.height - 10;
      const flipBelow = rawTop < 76;
      tip.style.left = leftPx + 'px';
      tip.style.top = (flipBelow ? Math.min(hostRect.height - 70, rawTop + 26) : rawTop) + 'px';
      tip.style.transform = flipBelow ? 'translate(-50%, 0)' : 'translate(-50%, -100%)';
      tip.classList.remove('opacity-0');
      tip.classList.add('opacity-100');
    }

    function hideTip() {
      activeIdx = -1;
      barRefs.forEach((b) => {
        b.colHighlight.setAttribute('opacity', '0');
        b.bar.setAttribute('fill', Number(b.d.amount) > 0 ? '#A63E20' : '#E3D7C6');
      });
      tip.classList.remove('opacity-100');
      tip.classList.add('opacity-0');
    }

    barRefs.forEach((b, idx) => {
      b.g.addEventListener('mouseenter', () => showTip(idx));
      b.g.addEventListener('focus', () => showTip(idx));
      b.g.addEventListener('click', (e) => { e.stopPropagation(); showTip(idx); });
    });
    svg.addEventListener('mouseleave', hideTip);
    document.addEventListener('click', (e) => {
      if (activeIdx >= 0 && !host.contains(e.target)) hideTip();
    });
  }

  // 2. Encaissements par canal — Anneau SVG sur mesure Latérite
  function renderTreasuryChart() {
    const host = document.getElementById('treasuryChartHost');
    const dataEl = document.getElementById('treasury-data');
    if (!host || !dataEl) return;

    let tres;
    try { tres = JSON.parse(dataEl.textContent); } catch (_) { return; }

    const segments = [
      { key: 'cash', label: 'Espèces', value: Number(tres.cash || 0), color: '#16233E' },
      { key: 'momo', label: 'Mobile Money', value: Number(tres.momo || 0), color: '#A63E20' },
      { key: 'bank', label: 'Virements confirmés', value: Number(tres.bank || 0), color: '#C88A2E' },
    ];
    const total = segments.reduce((s, x) => s + x.value, 0);
    if (total <= 0) return;

    const size = 210, cx = 105, cy = 105, r = 76, stroke = 22;
    const circ = 2 * Math.PI * r;

    host.innerHTML = '';
    const svg = svgEl('svg', {
      viewBox: '0 0 ' + size + ' ' + size,
      class: 'w-full h-full select-none',
      role: 'img',
      'aria-label': 'Répartition des encaissements par canal'
    });

    // Background track
    svg.appendChild(svgEl('circle', {
      cx, cy, r, fill: 'none', stroke: '#EBE2D4', 'stroke-width': stroke
    }));

    const centerLabel = document.getElementById('treasury-center-label');
    const centerValue = document.getElementById('treasury-center-value');
    const defaultLabel = centerLabel ? centerLabel.textContent : 'Total encaissé';
    const defaultValue = centerValue ? centerValue.textContent : fmtFcfa(total);
    const legendRows = document.querySelectorAll('[data-treasury-legend]');

    let offset = 0;
    const arcs = [];

    segments.forEach((seg) => {
      if (seg.value <= 0) return;
      const frac = seg.value / total;
      const dashLen = Math.max(2, frac * circ - 2.5);
      const circle = svgEl('circle', {
        cx, cy, r,
        fill: 'none',
        stroke: seg.color,
        'stroke-width': stroke,
        'stroke-dasharray': dashLen + ' ' + (circ - dashLen),
        'stroke-dashoffset': -offset,
        transform: 'rotate(-90 ' + cx + ' ' + cy + ')',
        class: 'cursor-pointer transition-all duration-200',
        tabindex: '0',
        'aria-label': seg.label + ' : ' + fmtFcfa(seg.value) + ' (' + Math.round(frac * 100) + ' %)'
      });
      offset += frac * circ;
      svg.appendChild(circle);
      arcs.push({ seg, frac, circle });
    });

    host.appendChild(svg);

    function highlight(key) {
      const found = arcs.find(a => a.seg.key === key);
      arcs.forEach((a) => {
        const active = !found || a.seg.key === key;
        a.circle.setAttribute('opacity', active ? '1' : '0.32');
        a.circle.setAttribute('stroke-width', (found && a.seg.key === key) ? String(stroke + 4) : String(stroke));
      });
      legendRows.forEach((row) => {
        row.classList.toggle('bg-sand-tint', !!found && row.dataset.treasuryLegend === key);
      });
      if (found && centerLabel && centerValue) {
        centerLabel.textContent = found.seg.label + ' (' + Math.round(found.frac * 100) + ' %)';
        centerValue.textContent = fmtFcfa(found.seg.value);
      } else if (centerLabel && centerValue) {
        centerLabel.textContent = defaultLabel;
        centerValue.textContent = defaultValue;
      }
    }

    arcs.forEach((a) => {
      a.circle.addEventListener('mouseenter', () => highlight(a.seg.key));
      a.circle.addEventListener('focus', () => highlight(a.seg.key));
      a.circle.addEventListener('click', () => highlight(a.seg.key));
    });
    svg.addEventListener('mouseleave', () => highlight(null));
    legendRows.forEach((row) => {
      row.addEventListener('mouseenter', () => highlight(row.dataset.treasuryLegend));
      row.addEventListener('mouseleave', () => highlight(null));
    });
  }

  // 3. Mini-courbes de tendance (Sparklines SVG sur les KPI héros)
  function renderSparklines() {
    document.querySelectorAll('[data-sparkline]').forEach((el) => {
      let pts;
      try { pts = JSON.parse(el.dataset.sparkline || '[]'); } catch (_) { return; }
      if (!Array.isArray(pts) || pts.length < 2) return;
      const max = Math.max(...pts, 1);
      const min = Math.min(...pts, 0);
      const span = Math.max(max - min, 1);
      const w = Number(el.dataset.sparkW || 136);
      const h = Number(el.dataset.sparkH || 34);
      const stroke = el.dataset.sparkColor || '#E8C07A';
      const fill = el.dataset.sparkFill || 'rgba(232,192,122,0.18)';

      const coords = pts.map((v, i) => {
        const x = (i / (pts.length - 1)) * (w - 4) + 2;
        const y = h - 4 - ((v - min) / span) * (h - 8);
        return [x, y];
      });
      const lineD = coords.map((c, i) => (i === 0 ? 'M' : 'L') + c[0].toFixed(1) + ' ' + c[1].toFixed(1)).join(' ');
      const areaD = lineD + ' L' + coords[coords.length - 1][0].toFixed(1) + ' ' + h + ' L' + coords[0][0].toFixed(1) + ' ' + h + ' Z';
      const last = coords[coords.length - 1];

      el.innerHTML =
        '<svg viewBox="0 0 ' + w + ' ' + h + '" class="w-full h-full overflow-visible" aria-hidden="true">' +
          '<path d="' + areaD + '" fill="' + fill + '"/>' +
          '<path d="' + lineD + '" fill="none" stroke="' + stroke + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>' +
          '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="2.8" fill="' + stroke + '"/>' +
        '</svg>';
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    renderSalesChart();
    renderTreasuryChart();
    renderSparklines();
  });
})();
