/* Preferencia visual local: ocultar o mostrar la barra lateral. Aplicar antes de pintar para evitar parpadeos. */
(() => {
  const root = document.documentElement;
  const key = 'dret.sidebar';
  try { if (localStorage.getItem(key) === 'collapsed') root.classList.add('sidebar-collapsed'); } catch (_) {}
  document.addEventListener('DOMContentLoaded', () => {
    const button = document.querySelector('.sidebar-toggle');
    if (!button) return;
    const update = () => {
      const collapsed = root.classList.contains('sidebar-collapsed');
      const label = collapsed ? 'Mostrar barra lateral' : 'Ocultar barra lateral';
      button.setAttribute('aria-label', label);
      button.title = label;
      button.setAttribute('aria-expanded', String(!collapsed));
    };
    button.addEventListener('click', () => {
      root.classList.toggle('sidebar-collapsed');
      try { localStorage.setItem(key, root.classList.contains('sidebar-collapsed') ? 'collapsed' : 'open'); } catch (_) {}
      update();
    });
    update();
  });
})();
