/* Mejora progresiva: selección explícita por ID y controles nativos de teclado. */
(() => {
  const reglas = new Map();
  const initial = document.getElementById('operacion-inicial');
  if (initial) {
    const op = JSON.parse(initial.textContent);
    if (op) reglas.set(String(op.id), op.requiere_fecha_final);
  }
  const operacion = document.getElementById('id_tipo_operacion');
  const final = document.getElementById('id_fecha_final');
  function mostrarRegla() {
    if (!final || !operacion) return;
    const regla = reglas.get(operacion.value);
    final.required = regla === true;
    document.getElementById('regla-fecha-final').textContent = !operacion.value
      ? 'Seleccione una operación para revisar su regla de fecha final.'
      : regla === true ? 'Esta operación requiere fecha final; puede ser igual al inicio.'
      : regla === false ? 'La fecha final es opcional para esta operación.'
      : 'Regla de fecha final pendiente de revisión. No se admite el alta manual hasta definirla.';
  }
  operacion?.addEventListener('change', mostrarRegla);
  mostrarRegla();
  /* Alta y edición: un solo campo que sugiere coincidencias mientras se escribe.
     El <select> original sigue guardando el ID; sin JavaScript se usa tal cual. */
  function combo(container) {
    const input = container.querySelector('input');
    const select = container.querySelector('select');
    const status = container.querySelector('[aria-live]');
    const list = document.createElement('ul');
    list.className = 'combo-lista';
    list.id = input.id + '_lista';
    list.setAttribute('role', 'listbox');
    list.hidden = true;
    input.after(list);
    container.classList.add('combo');
    for (const [k, v] of Object.entries({role: 'combobox', 'aria-autocomplete': 'list',
      'aria-expanded': 'false', 'aria-controls': list.id})) input.setAttribute(k, v);
    select.hidden = true;
    document.querySelectorAll(`label[for="${select.id}"]`).forEach(l => { l.htmlFor = input.id; });
    let results = [], active = -1, timer, controller, revision = 0, pending = false;
    const elegido = () => container.classList.toggle('combo-elegido', Boolean(select.value));
    if (select.value) input.value = container.dataset.elegido;
    status.textContent = '';
    elegido();
    function cerrar() {
      list.hidden = true;
      active = -1;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
    }
    function activar(n) {
      active = n;
      [...list.children].forEach((li, i) => li.setAttribute('aria-selected', String(i === n)));
      if (n < 0) return input.removeAttribute('aria-activedescendant');
      input.setAttribute('aria-activedescendant', list.children[n].id);
      list.children[n].scrollIntoView({block: 'nearest'});
    }
    function elegir(obj) {
      if (![...select.options].some(o => o.value === String(obj.id))) select.add(new Option(obj.label, obj.id));
      select.value = String(obj.id);
      input.value = obj.nombre;
      status.textContent = obj.detalle;
      elegido();
      cerrar();
      select.dispatchEvent(new Event('change'));
    }
    function resaltar(texto, termino) {
      const plano = t => [...t].map(c => c.normalize('NFD')[0].toLowerCase()).join('');
      const i = termino ? plano(texto).indexOf(plano(termino)) : -1;
      if (i < 0) return [texto];
      const mark = document.createElement('mark');
      mark.textContent = texto.slice(i, i + termino.length);
      return [texto.slice(0, i), mark, texto.slice(i + termino.length)];
    }
    function pintar(termino) {
      list.replaceChildren(...results.map((obj, i) => {
        const li = document.createElement('li');
        li.id = `${list.id}_${i}`;
        li.setAttribute('role', 'option');
        const nombre = document.createElement('span');
        nombre.append(...resaltar(obj.nombre, termino));
        const extra = document.createElement('small');
        extra.textContent = obj.detalle;
        li.append(nombre, extra);
        // mousedown evita que el campo pierda el foco antes de elegir.
        li.addEventListener('mousedown', event => event.preventDefault());
        li.addEventListener('click', () => elegir(obj));
        return li;
      }));
      list.hidden = !results.length;
      input.setAttribute('aria-expanded', String(!list.hidden));
      activar(termino && results.length ? 0 : -1);
      status.textContent = !results.length ? 'Sin coincidencias. Pruebe con otras letras.'
        : results.length === 20 ? 'Se muestran 20. Escriba más letras para acotar.' : '';
    }
    async function buscar(termino) {
      const actual = ++revision;
      controller?.abort();
      controller = new AbortController();
      pending = true;
      try {
        const url = new URL(container.dataset.endpoint, window.location.origin);
        url.searchParams.set('q', termino);
        url.searchParams.set('modo', container.dataset.modo);
        const response = await fetch(url, {signal: controller.signal, headers: {'Accept': 'application/json'}});
        if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('respuesta');
        const data = await response.json();
        if (actual !== revision) return;
        pending = false;
        results = data.results;
        for (const obj of results) if ('requiere_fecha_final' in obj) reglas.set(String(obj.id), obj.requiere_fecha_final);
        if (document.activeElement === input) pintar(termino);
      } catch (error) {
        if (error.name === 'AbortError' || actual !== revision) return;
        pending = false;
        cerrar();
        status.textContent = 'No se pudo consultar. Revise la sesión o inténtelo nuevamente.';
      }
    }
    input.addEventListener('input', () => {
      clearTimeout(timer);
      revision++;
      controller?.abort();
      pending = true;
      // Cambiar el texto anula lo elegido: nunca se guarda otra ficha que la visible.
      if (select.value) {
        select.value = '';
        elegido();
        select.dispatchEvent(new Event('change'));
      }
      timer = setTimeout(() => buscar(input.value.trim()), 150);
    });
    const abrir = () => { if (list.hidden && !select.value) buscar(input.value.trim()); };
    input.addEventListener('focus', () => { if (select.value) input.select(); else abrir(); });
    input.addEventListener('click', abrir);
    input.addEventListener('blur', () => {
      cerrar();
      if (input.value.trim() && !select.value) status.textContent = 'Elija una opción de la lista.';
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        if (list.hidden) return abrir();
        const paso = event.key === 'ArrowDown' ? 1 : -1;
        activar((active + paso + results.length) % results.length);
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (!pending && !list.hidden && active >= 0) elegir(results[active]);
      } else if (event.key === 'Escape' && !list.hidden) {
        event.preventDefault();
        cerrar();
      }
    });
  }
  document.querySelectorAll('[data-autocompletado]').forEach(container => {
    if ('combo' in container.dataset) return combo(container);
    const input = container.querySelector('input');
    const select = container.querySelector('select');
    const status = container.querySelector('[aria-live]');
    let timer, controller;
    let revision = 0;
    async function buscar() {
      const currentRevision = ++revision;
      controller?.abort();
      controller = new AbortController();
      status.textContent = 'Buscando…';
      try {
        const url = new URL(container.dataset.endpoint, window.location.origin);
        url.searchParams.set('q', input.value);
        url.searchParams.set('modo', container.dataset.modo);
        if (select.dataset.grupo) url.searchParams.set('grupo', select.dataset.grupo);
        const response = await fetch(url, {signal: controller.signal, headers: {'Accept': 'application/json'}});
        if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('respuesta');
        const {results} = await response.json();
        if (currentRevision !== revision) return;
        const selected = select.value;
        const option = selected ? select.selectedOptions[0]?.cloneNode(true) : null;
        select.replaceChildren(new Option('Seleccione…', ''));
        // Conservar la selección existente; nunca elegir la primera coincidencia.
        if (option && !results.some(obj => String(obj.id) === selected)) select.append(option);
        for (const obj of results) {
          select.add(new Option(obj.label, obj.id));
          if ('requiere_fecha_final' in obj) reglas.set(String(obj.id), obj.requiere_fecha_final);
        }
        select.value = selected;
        status.textContent = results.length ? `${results.length} coincidencias (máximo 20). Seleccione la ficha.` : 'Sin coincidencias. Pruebe otro fragmento.';
        mostrarRegla();
      } catch (error) {
        if (error.name !== 'AbortError' && currentRevision === revision) status.textContent = 'No se pudo consultar. Revise la sesión o inténtelo nuevamente.';
      }
    }
    input.addEventListener('input', () => {
      clearTimeout(timer);
      // Invalidar la consulta anterior antes del siguiente debounce.
      revision++;
      controller?.abort();
      timer = setTimeout(buscar, 250);
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter') {
        event.preventDefault();
        clearTimeout(timer);
        buscar();
      }
    });
    if (select === operacion) buscar();
  });
})();
