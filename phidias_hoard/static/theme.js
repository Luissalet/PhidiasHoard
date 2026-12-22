// Dark by default; light when the person chose it here or their system asks for it and they chose nothing.
(() => {
  const KEY = 'phidias.theme';
  const now = () => { let kept = null; try { kept = localStorage.getItem(KEY); } catch { /* private window */ } return kept === 'light' || kept === 'dark' ? kept : matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'; };
  const apply = () => { document.documentElement.dataset.theme = now(); dispatchEvent(new Event('phidias:theme')); };
  apply();
  window.switchTheme = () => { try { localStorage.setItem(KEY, now() === 'light' ? 'dark' : 'light'); } catch { /* private window */ } apply(); };
  // The light on a key follows the pointer (hoard-theme.css).
  addEventListener('pointermove', (e) => { const k = e.target.closest?.('.h-btn'); if (k) k.style.setProperty('--x', `${e.clientX - k.getBoundingClientRect().x}px`); }, { passive: true });
})();
