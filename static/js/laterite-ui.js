(function () {
  const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // 1. Animation sobre des chiffres héros (≤ 550 ms, respecte prefers-reduced-motion)
  function initCountUps() {
    if (reducedMotion) return;
    document.querySelectorAll('[data-count-up]').forEach((el) => {
      const raw = Number(el.dataset.countUp);
      if (!Number.isFinite(raw) || raw <= 0) return;
      const suffix = el.dataset.countSuffix != null ? el.dataset.countSuffix : '\u00a0FCFA';
      const duration = 520;
      const start = performance.now();
      const from = raw * 0.72;
      function frame(now) {
        const t = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - t, 3);
        const val = Math.round(from + (raw - from) * eased);
        el.textContent = val.toLocaleString('fr-FR').replace(/\s/g, '\u202f') + suffix;
        if (t < 1) requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });
  }

  // 2. Indicateur de connexion réseau discret + événement global
  function initNetworkStatus() {
    const pill = document.getElementById('net-status-pill');
    const dot = document.getElementById('net-status-dot');
    const label = document.getElementById('net-status-label');
    function update() {
      const online = navigator.onLine !== false;
      document.documentElement.dataset.network = online ? 'online' : 'offline';
      if (pill && dot && label) {
        if (online) {
          pill.className = 'hidden sm:inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-1 text-[11px] font-medium text-ink-secondary';
          dot.className = 'h-1.5 w-1.5 rounded-full bg-savannah';
          label.textContent = 'En ligne';
        } else {
          pill.className = 'inline-flex items-center gap-1.5 rounded-full border border-[#E6B8B3] bg-[#F9E6E4] px-2.5 py-1 text-[11px] font-semibold text-[#821D13]';
          dot.className = 'h-1.5 w-1.5 rounded-full bg-[#B42318] animate-pulse';
          label.textContent = 'Hors ligne';
        }
      }
      window.dispatchEvent(new CustomEvent('batipro:network', { detail: { online } }));
    }
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    update();
  }

  // 3. Palette de commande globale Ctrl+K / ⌘K (filtrée par RBAC côté serveur)
  function initCommandPalette() {
    const modal = document.getElementById('cmdk-modal');
    const input = document.getElementById('cmdk-input');
    const resultsEl = document.getElementById('cmdk-results');
    const triggerBtns = document.querySelectorAll('[data-cmdk-open]');
    if (!modal || !input || !resultsEl) return;

    let open = false;
    let items = [];
    let selectedIdx = 0;
    let timer = null;
    let controller = null;

    function renderGroup(title, list, startIdx) {
      if (!list || !list.length) return '';
      let html = '<div class="px-3 pt-2.5 pb-1 text-[10px] font-bold uppercase tracking-wider text-ink-muted">' + title + '</div>';
      list.forEach((it, i) => {
        const idx = startIdx + i;
        const active = idx === selectedIdx;
        const badge = it.badge ? '<span class="rounded-full bg-sand-deep px-2 py-0.5 text-[10px] font-semibold text-indigo shrink-0">' + escapeHtml(it.badge) + '</span>' : '';
        const meta = it.meta ? '<span data-cmdk-meta class="font-mono text-xs font-semibold ' + (active ? 'text-[#E8C07A]' : (it.low ? 'text-accent' : 'text-indigo')) + ' tabular-nums shrink-0">' + escapeHtml(it.meta) + '</span>' : '';
        html += '<a href="' + escapeHtml(it.url) + '" data-cmdk-idx="' + idx + '" class="cmdk-row flex items-center justify-between gap-3 mx-2 px-3 py-2.5 rounded-lg transition-colors ' + (active ? 'bg-indigo text-[#FAF6EF]' : 'text-ink hover:bg-surface-muted') + '">' +
          '<div class="min-w-0">' +
            '<div class="text-[13px] font-semibold truncate ' + (active ? 'text-[#FAF6EF]' : 'text-indigo') + '">' + escapeHtml(it.title) + '</div>' +
            (it.subtitle ? '<div class="text-[11px] truncate ' + (active ? 'text-[#C1CDE0]' : 'text-ink-muted') + '">' + escapeHtml(it.subtitle) + '</div>' : '') +
          '</div>' +
          '<div class="flex items-center gap-2 shrink-0">' + meta + badge + '</div>' +
        '</a>';
      });
      return html;
    }

    function escapeHtml(s) {
      return String(s || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    function render(data) {
      items = [];
      let html = '';
      const groups = [
        ['Navigation', data.nav || []],
        ['Factures', data.invoices || []],
        ['Clients', data.clients || []],
        ['Articles en dépôt', data.products || []],
      ];
      groups.forEach(([label, arr]) => {
        if (!arr.length) return;
        const start = items.length;
        items.push(...arr);
        html += renderGroup(label, arr, start);
      });
      if (!items.length) {
        html = '<div class="px-4 py-10 text-center text-xs text-ink-muted">Aucun résultat pour « ' + escapeHtml(data.query || '') + ' ».</div>';
      }
      if (selectedIdx >= items.length) selectedIdx = 0;
      resultsEl.innerHTML = html;
      resultsEl.querySelectorAll('[data-cmdk-idx]').forEach((a) => {
        a.addEventListener('mouseenter', () => {
          selectedIdx = Number(a.dataset.cmdkIdx);
          updateSelection();
        });
      });
    }

    function updateSelection() {
      resultsEl.querySelectorAll('[data-cmdk-idx]').forEach((a) => {
        const active = Number(a.dataset.cmdkIdx) === selectedIdx;
        a.className = 'cmdk-row flex items-center justify-between gap-3 mx-2 px-3 py-2.5 rounded-lg transition-colors ' + (active ? 'bg-indigo text-[#FAF6EF]' : 'text-ink hover:bg-surface-muted');
        const titleEl = a.querySelector('div > div:first-child');
        const subEl = a.querySelector('div > div:nth-child(2)');
        if (titleEl) titleEl.className = 'text-[13px] font-semibold truncate ' + (active ? 'text-[#FAF6EF]' : 'text-indigo');
        if (subEl) subEl.className = 'text-[11px] truncate ' + (active ? 'text-[#C1CDE0]' : 'text-ink-muted');
        const metaEl = a.querySelector('[data-cmdk-meta]');
        if (metaEl) metaEl.className = 'font-mono text-xs font-semibold ' + (active ? 'text-[#E8C07A]' : 'text-indigo') + ' tabular-nums shrink-0';
        if (active) a.scrollIntoView({ block: 'nearest' });
      });
    }

    async function fetchResults(q) {
      if (controller) controller.abort();
      controller = new AbortController();
      try {
        const res = await fetch('/api/search/?q=' + encodeURIComponent(q), {
          headers: { 'Accept': 'application/json' },
          signal: controller.signal
        });
        if (!res.ok) return;
        const data = await res.json();
        selectedIdx = 0;
        render(data);
      } catch (_) {}
    }

    function openPalette() {
      open = true;
      modal.classList.remove('hidden');
      modal.setAttribute('aria-hidden', 'false');
      document.body.dataset.cmdkOpen = '1';
      input.value = '';
      setTimeout(() => input.focus(), 10);
      fetchResults('');
    }

    function closePalette() {
      open = false;
      modal.classList.add('hidden');
      modal.setAttribute('aria-hidden', 'true');
      delete document.body.dataset.cmdkOpen;
    }

    triggerBtns.forEach((b) => b.addEventListener('click', openPalette));
    modal.addEventListener('click', (e) => {
      if (e.target === modal || e.target.closest('[data-cmdk-close]')) closePalette();
    });

    input.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => fetchResults(input.value.trim()), 110);
    });

    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (open) closePalette(); else openPalette();
        return;
      }
      if (!open) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        closePalette();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (items.length) { selectedIdx = (selectedIdx + 1) % items.length; updateSelection(); }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (items.length) { selectedIdx = (selectedIdx - 1 + items.length) % items.length; updateSelection(); }
      } else if (e.key === 'Enter' && items[selectedIdx]) {
        e.preventDefault();
        window.location.href = items[selectedIdx].url;
      }
    });
  }

  // 4. Enregistrement Service Worker PWA
  function initServiceWorker() {
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
      });
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initCountUps();
    initNetworkStatus();
    initCommandPalette();
    initServiceWorker();
  });
})();
