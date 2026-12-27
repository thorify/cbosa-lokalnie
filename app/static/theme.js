// przed pierwszym malowaniem, żeby nie mignął zły motyw
(() => {
  let t = null;
  try { t = localStorage.getItem('motyw'); } catch {}
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
})();
