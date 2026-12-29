(() => {
  const subir = document.querySelector('[data-subir]');
  if (subir) {
    const input = subir.querySelector('input[type=file]');
    const zona = subir.querySelector('.imp-zona');
    const nombre = subir.querySelector('[data-nombre]');
    const mostrar = () => {
      if (!input.files.length) return;
      nombre.textContent = input.files[0].name;
      zona.classList.add('imp-zona-lista');
    };
    input.addEventListener('change', mostrar);
    for (const tipo of ['dragenter', 'dragover']) zona.addEventListener(tipo, event => {
      event.preventDefault();
      zona.classList.add('imp-zona-encima');
    });
    for (const tipo of ['dragleave', 'drop']) zona.addEventListener(tipo, () => zona.classList.remove('imp-zona-encima'));
    zona.addEventListener('drop', event => {
      event.preventDefault();
      if (!event.dataTransfer.files.length) return;
      input.files = event.dataTransfer.files;
      mostrar();
    });
    mostrar();
  }
  document.querySelectorAll('[data-un-dia]').forEach(boton => boton.addEventListener('click', () => {
    boton.parentElement.querySelector('input').value = boton.dataset.unDia;
    boton.dispatchEvent(new Event('change', {bubbles: true}));
  }));
  document.querySelector('[data-un-dia-todos]')?.addEventListener('click', () => {
    // Respeta las fechas que ya se escribieron.
    document.querySelectorAll('[data-un-dia]').forEach(boton => {
      if (!boton.parentElement.querySelector('input').value) boton.click();
    });
  });
  // Si cambia una marca o decisión, el número del botón ya no es exacto.
  const guardar = document.querySelector('[data-guardar]');
  document.querySelector('[data-revision]')?.addEventListener('change', () => { if (guardar) guardar.textContent = 'Guardar'; });
  // Evita enviar dos veces; se desactiva después para no perder el valor del botón.
  document.querySelectorAll('[data-subir],[data-revision]').forEach(form => form.addEventListener('submit', event => {
    if (event.defaultPrevented) return;
    const boton = event.submitter;
    setTimeout(() => {
      form.querySelectorAll('button[type=submit]').forEach(b => { b.disabled = true; });
      if (boton && boton.value !== 'cancelar') boton.textContent = form.matches('[data-subir]') ? 'Leyendo archivo…' : 'Guardando…';
    });
  }));
  window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
})();
