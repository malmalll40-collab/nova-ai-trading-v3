// Apply before first paint. Only the display preference is persisted.
'use strict';
(() => {
  try {
    if (localStorage.getItem('nova-display-theme') === 'light')
      document.documentElement.dataset.theme = 'light';
  } catch { /* Storage may be disabled. */ }
})();
