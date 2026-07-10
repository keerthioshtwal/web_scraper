document.addEventListener('DOMContentLoaded', () => {
  const scrollButton = document.getElementById('scrollTopBtn');
  const form = document.getElementById('headlineForm');
  const indicator = document.getElementById('loadingIndicator');
  const themeToggle = document.getElementById('themeToggleBtn');

  window.addEventListener('scroll', () => {
    if (window.scrollY > 400) {
      scrollButton.style.display = 'block';
    } else {
      scrollButton.style.display = 'none';
    }
  });

  scrollButton?.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  form?.addEventListener('submit', () => {
    indicator?.classList.remove('d-none');
    indicator?.classList.add('d-flex');
  });

  // Theme toggle
  function applyTheme(dark) {
    if (dark) document.body.classList.add('dark-theme'); else document.body.classList.remove('dark-theme');
  }
  try {
    const stored = localStorage.getItem('newspulse_dark');
    applyTheme(stored === '1');
  } catch (e) {}

  themeToggle?.addEventListener('click', () => {
    const isDark = document.body.classList.toggle('dark-theme');
    try { localStorage.setItem('newspulse_dark', isDark ? '1' : '0'); } catch (e) {}
  });

  // Auto-refresh polling
  const autoToggle = document.getElementById('autoRefreshToggle');
  const autoIntervalInput = document.getElementById('autoRefreshInterval');
  let pollTimer = null;

  // restore stored auto-refresh preference
  try {
    const autoStored = localStorage.getItem('newspulse_auto');
    const autoIntervalStored = localStorage.getItem('newspulse_auto_interval');
    if (autoIntervalStored && autoIntervalInput) autoIntervalInput.value = autoIntervalStored;
    if (autoToggle) {
      autoToggle.checked = autoStored === '1';
      if (autoToggle.checked) startPolling();
    }
  } catch (e) {}

  function serializeFormToParams(form) {
    const params = new URLSearchParams();
    new FormData(form).forEach((v, k) => params.append(k, v));
    return params.toString();
  }

  async function refreshHeadlines() {
    try {
      const form = document.getElementById('headlineForm');
      const qs = serializeFormToParams(form);
      const url = `${location.origin}${location.pathname.replace(/\/$/, '')}/headlines?${qs}`;
      const resp = await fetch(url, { cache: 'no-store' });
      if (!resp.ok) return;
      const html = await resp.text();
      const parser = new DOMParser();
      const doc = parser.parseFromString(html, 'text/html');
      const newSection = doc.getElementById('headlines-section');
      const existing = document.getElementById('headlines-section');
      if (newSection && existing) {
        // detect new headlines
        const oldLinks = collectCurrentLinks(existing);
        existing.innerHTML = newSection.innerHTML;
        const newLinks = collectCurrentLinks(existing);
        const added = newLinks.filter(l => !oldLinks.includes(l));
        if (added.length > 0) {
          const firstHeadlineEl = existing.querySelector('.news-card h3');
          const firstHeadline = firstHeadlineEl ? firstHeadlineEl.textContent.trim() : `${added.length} new headlines`;
          showDesktopNotification(`${added.length} new headlines`, firstHeadline);
          showToast(`${added.length} new headlines`, firstHeadline);
        }
      }
    } catch (e) {
      console.error('Auto-refresh failed', e);
    }
  }

  function collectCurrentLinks(container) {
    try {
      const links = Array.from(container.querySelectorAll('.news-card a[target="_blank"]'))
        .map(a => a.getAttribute('href'))
        .filter(Boolean);
      return links;
    } catch (e) { return []; }
  }

  // Desktop notification helper
  function showDesktopNotification(title, body) {
    try {
      if (!('Notification' in window)) return;
      if (Notification.permission === 'granted') {
        new Notification(title, { body });
      } else if (Notification.permission !== 'denied') {
        Notification.requestPermission().then(permission => {
          if (permission === 'granted') new Notification(title, { body });
        });
      }
    } catch (e) { /* ignore */ }
  }

  // In-page toast using Bootstrap
  function showToast(title, body) {
    try {
      let container = document.getElementById('toastContainer');
      if (!container) {
        container = document.createElement('div');
        container.id = 'toastContainer';
        container.className = 'position-fixed top-0 end-0 p-3';
        container.style.zIndex = 1080;
        document.body.appendChild(container);
      }
      const toastEl = document.createElement('div');
      toastEl.className = 'toast align-items-center text-bg-primary border-0 show';
      toastEl.setAttribute('role', 'alert');
      toastEl.setAttribute('aria-live', 'assertive');
      toastEl.setAttribute('aria-atomic', 'true');
      toastEl.innerHTML = `
        <div class="d-flex">
          <div class="toast-body">
            <strong>${title}</strong><div class="small">${body}</div>
          </div>
          <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
        </div>
      `;
      container.appendChild(toastEl);
      // auto-remove after 6s
      setTimeout(() => { try { toastEl.classList.remove('show'); toastEl.remove(); } catch (e) {} }, 6000);
    } catch (e) { console.error(e); }
  }

  function startPolling() {
    stopPolling();
    const secs = Math.max(5, parseInt(autoIntervalInput?.value || '60', 10));
    try { localStorage.setItem('newspulse_auto_interval', String(secs)); } catch (e) {}
    pollTimer = setInterval(refreshHeadlines, secs * 1000);
  }

  function stopPolling() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }

  autoToggle?.addEventListener('change', (e) => {
    try { localStorage.setItem('newspulse_auto', e.target.checked ? '1' : '0'); } catch (err) {}
    if (e.target.checked) startPolling(); else stopPolling();
  });
  autoIntervalInput?.addEventListener('change', () => {
    try { localStorage.setItem('newspulse_auto_interval', String(autoIntervalInput.value)); } catch (e) {}
    if (autoToggle?.checked) startPolling();
  });
});
