# Sistema interno de control de justificaciones de asistencia

**Versión:** 1.0 · **Idioma de la aplicación:** español (Perú) · **Zona horaria:** America/Lima  
**Destino:** repositorio GitHub conectado a Codex Cloud  
**Estado:** especificación de implementación del primer producto funcional (MVP).

## 1. Propósito y alcance

Construir una aplicación administrativa para registrar, consultar, corregir, importar y exportar **justificaciones de asistencia** del personal de una entidad pública. Actualmente se usan hojas físicas y un libro de Excel. La aplicación reemplazará la edición diaria del libro cuando resulte conveniente, **sin eliminar** la posibilidad de importar nuevas hojas Excel ni exportar resultados.

Usuarios previstos: aproximadamente 2–3 concurrentes, y otros encargados que asumirán el trabajo en el futuro. Prioridades: integridad histórica, búsquedas rápidas, operación sencilla, continuidad del servicio, trazabilidad y privacidad.

**No construir** un sistema de marcación biométrica, control horario en tiempo real, planillas, cálculos de pago, saldo oficial de vacaciones, ni una web comercial. No asumir que registrar una justificación equivale a que esta surta efectos administrativos.

## 2. Arquitectura y condiciones de ejecución

- Backend: **Python + Django**, versión estable compatible con despliegue previsto; Django ORM, vistas/formularios del servidor. Evitar SPA/Node y complejidad innecesaria.
- Base de datos: **SQLite** para desarrollo y pruebas, **PostgreSQL (Neon)** para producción por variable `DATABASE_URL`. Migraciones Django compatibles con ambos motores; verificar incompatibilidades de SQL y pruebas en PostgreSQL antes de producción.
- Despliegue futuro: **Vercel** para aplicación Django y **Neon** para PostgreSQL; separar configuración por entorno y no asumir almacenamiento persistente local en Vercel. Usar almacenamiento externo solo si en el futuro se autoriza conservar adjuntos.
- Presentación: plantillas Django con HTML accesible, CSS sencillo (propio o framework ligero con archivos locales), JavaScript progresivo mínimo. No exigir un proceso de compilación frontend ni una versión reciente de VS Code.
- Autenticación: sistema de usuarios Django, contraseñas hasheadas, sesiones, protección CSRF. Acceso autenticado para cualquier dato de personal.
- Internacionalización: textos en español; `TIME_ZONE = 'America/Lima'`, `USE_TZ = True`; fechas visibles `dd/mm/aaaa` y horas en formato 24 horas. Guardar fechas como `DateField` y horas como `TimeField`, no strings.
- Privacidad: los datos reales de empleados deben quedar fuera de repositorios, logs y despliegues externos hasta contar con autorización institucional. Probar con datos inventados/anonimizados. No subir el Excel real al GitHub por defecto.
- No incorporar servicios pagos, OCR, IA externa ni procesos automáticos de correo en MVP.

## 3. Terminología y modelo conceptual

### 3.1 Trabajador

Campos: `id` interno (PK), `apellidos_nombres` obligatorio, `dni` opcional (string, preservar ceros iniciales), `area` opcional (texto libre en MVP), `estado` activo/inactivo, `created_at`, `updated_at`.

- Registrar únicamente con nombre, aun si falta DNI y área.
- Autocompletar por **cualquier fragmento del nombre**, sin distinguir mayúsculas ni tildes cuando sea viable; mostrar activos primero, pero permitir seleccionar inactivos.
- Evitar duplicados de manera asistida: advertir por coincidencias normalizadas de nombre y por DNI existente; **no bloquear automáticamente homónimos**. No fijar nombre como único.
- Si alguien regresa, reactivar su ficha histórica en lugar de crear otra; nunca eliminar en cascada sus registros.
- Conservación de nombres: no modificar silenciosamente el texto original o sus posibles errores de codificación; admitir corrección manual.

### 3.2 Catálogo `TipoDocumento`

Campos: `id`, `codigo_externo` opcional, `nombre`, `activo`, timestamps. Valores iniciales detectados en registros: `Papeleta de Permiso | 01`, `Oficio | 03`, `Memorandum | 04`, `Informe | 05`, `Carta | 06`, `Solicitud | 07`, `Otros | 09`. Conservar códigos como texto con ceros a la izquierda y normalizar espacios sin cambiar la semántica. Catalogar otros valores válidos detectados al importar, previa revisión.

### 3.3 Catálogo `TipoOperacion`

Campos: `id`, `codigo_externo` opcional, `nombre`, `requiere_fecha_final` (booleano), `activo`, `grupo_especial` (`NINGUNO`, `VACACIONES`, `SINDICAL`) y timestamps. Precargar desde hoja `OJO` y cotejar con las operaciones de los registros; no inventar código donde `OJO` solo trae nombre. Si falta una regla SI/NO en la hoja, dejarla **pendiente de revisión** antes de fijar obligación; no interpretar celdas vacías como `NO` de forma silenciosa.

- Tipo de operación y tipo de documento son catálogos distintos y **ambos con autocompletado**.
- Administrador puede agregar, editar y desactivar entradas; preservar referencias históricas e impedir eliminación destructiva si ya se usaron.
- Permitir indicar y ajustar si una operación requiere fecha final, incluso cuando inicio y fin sean el mismo día.
- `grupo_especial` alimenta las secciones dedicadas sin acoplarlas al nombre literal. Sembrar `Vacaciones`, `Vacaciones 1/2 Jornada` bajo `VACACIONES` (mostrar subtipo en la interfaz), `Permiso Sindical` bajo `SINDICAL` (interfaz titulada “Licencias sindicales”). Verificar con el usuario cualquier categoría sindical adicional antes de incluirla.

### 3.4 `PeriodoAsistencia`

Campos: `id`, `titulo` (p.ej. «Octubre 2026»), `fecha_inicio`, `fecha_fin` opcional mientras está abierto, `estado` (`ABIERTO`, `CERRADO`, `PROCESADO`), `fecha_cierre` opcional, `fecha_procesamiento` opcional, `notas`, timestamps.

- Los periodos **no coinciden necesariamente con meses naturales**. Ejemplo: periodo octubre 2026, del **07/09/2026 al 09/10/2026**. El siguiente empieza **12/10/2026** y su fecha final no está definida en el Excel.
- El encargado administra rangos y estados; no inferir la fecha final del título de una hoja incompleta.
- Distinguir `CERRADO` (registro ordinario concluido) de `PROCESADO` (información enviada/cargada al sistema externo); la transición es manual con permisos y fecha auditada.
- **Permitir agregar justificaciones a periodos cerrados o procesados**. No cambiar el estado del periodo al hacerlo.
- La asignación al periodo es explícita, editable y visible; no mover automáticamente a otro periodo por fecha de movimiento. Advertir si la fecha cae fuera de su rango, pero permitir excepción motivada, ya que los periodos pueden tener cortes administrativos.
- Evitar solapamientos accidentales entre periodos con aviso en formulario; no bloquear si existe una excepción autorizada.

### 3.5 `Justificacion`

Campos: `id`, `periodo_id` FK PROTECT, `trabajador_id` FK PROTECT, `tipo_documento_id` FK PROTECT, `tipo_operacion_id` FK PROTECT, `fecha_movimiento` opcional durante importación de legados/incompletos (obligatoria para alta manual normal), `fecha_final` opcional/obligatoria según regla del tipo de operación, `hora_salida` opcional, `hora_retorno` opcional, `observaciones` texto opcional, `cud` texto opcional, `fecha_recepcion` opcional (cuándo llegó físicamente), `created_at` (cuándo se registró en la app), `created_by`, `updated_at`, `updated_by`, `es_registro_tardio` derivado o calculado con fecha real de captura y `fecha_cierre`/`fecha_procesamiento`, `fuente` (`MANUAL`, `EXCEL`), `lote_importacion_id` opcional, `fila_origen` opcional, `item_origen` opcional.

- **No equiparar** `fecha_movimiento`, `fecha_recepcion`, `created_at` y `fecha_final`.
- No calcular tardanza de forma retroactiva para registros históricos migrados, pues no se conoce su fecha original de digitación: mostrar `Sin determinar`/`Importado` cuando corresponda.
- La fecha final puede ser igual a fecha de movimiento. Si ambas existen, validar `fecha_final >= fecha_movimiento`; en legados contradictorios, marcar observación de importación sin perder el dato crudo.
- Salida y retorno aplican principalmente a papeletas, pero **no imponer** que solo las papeletas admitan horas: el Excel tiene horas en otros documentos. Horas: permitir nulos independientes y registrar advertencias razonables (sin asumir turnos ni cruce de medianoche).
- `cud` es texto: puede incluir guiones o múltiples códigos; conservar formato literal. Opcional para papeletas y demás documentos; no imponer unicidad global sin definición institucional verificada.
- No calcular saldo vacacional automáticamente. Para vacaciones: fechas y duración **calendaria informativa** si inicio/fin conocidos, etiquetada como tal; evitar contar días hábiles o descontar saldos, sobre todo en `Vacaciones 1/2 Jornada`.
- Edición controlada y auditoría de quién cambió qué. Si se necesita borrar un registro, preferir anulación lógica con motivo, fecha y usuario frente a borrado físico.

### 3.6 `LoteImportacion` y `IncidenciaImportacion`

Lote: archivo/nombre original (sin almacenar contenido sensible indefinidamente), checksum SHA-256, fecha, usuario, hoja, periodo elegido, total leídos, insertados, omitidos, alertas, estado, reglas aplicadas. Incidencia: número de fila, campo, mensaje, severidad, valor original mínimo necesario; evitar volcar PII en logs.

`HistorialCambio`/auditoría: entidad, ID, acción, autor, fecha, campos modificados y valores previos/nuevos con control de acceso. No registrar contraseñas ni secretos.

## 4. Reglas de importación de XLSX (críticas)

**Archivo de referencia facilitado por el usuario:** `FORMATO CONTROL DE ASISTENCIA 2026.xlsx`. **Aclaraciones de referencia:** `asistencias_instructions.txt`. El archivo real se utilizará localmente/privadamente; no subirlo a GitHub ni sembrar la base de datos pública con datos personales.

### 4.1 Estructura real inspeccionada

- Hoja `OJO`: guía y catálogo de operaciones en columnas B/C; encabezados fila 9 (`TIPO`, `LLEVA FECHA FINAL`); operaciones hasta fila 42. También contiene una sección separada de permisos justificados según RDR: no confundirla con catálogo de operaciones; no implementar sus reglas RDR sin requerimiento adicional.
- Hoja `OCTUBRE DEL 7.9.26 AL 9.10.26`: periodo del 07/09/2026 al 09/10/2026. **427 filas de registros identificables** por item numérico y nombre, filas 5–431.
- Hoja `NOVIEMBRE 12.10.26 AL `: periodo desde 12/10/2026, fecha final aún no confirmada. **84 filas identificables**, filas 5–88.
- Total inicial identificable: **511 filas**. Son conteos de filas estructuradas, no garantía de que todas sean completas o válidas.
- Encabezado de dos filas: fila 2 y fila 3. Mapeo de columnas: `A=Items`, `B=Apellidos y Nombres`, `C=Tipo Documento`, `D=Tipo Operación`, `E=Fecha Movimiento`, `F=Salida Hora`, `G=Salida Minuto`, `H=Retorno Hora`, `I=Retorno Minuto`, `J=Observaciones`, `K=Fecha Final`, `L=N° CUD`. No procesar columnas `M:AD` sin inspección explícita.
- `B` contiene en muchos casos `APELLIDOS NOMBRES | DNI`, con DNI opcional y a veces vacío; separar por el **último** delimitador `|`, preservar el nombre y validar que la parte de DNI sea plausible antes de asignarla; en caso contrario no perder el texto crudo.
- `C` y `D` contienen valores `Nombre | código` (p.ej. `Papeleta de Permiso | 01`, `Vacaciones | 05`); preservar código como texto.
- `E`/`K` pueden estar codificadas como fechas Excel; `F:I` son horas/minutos en columnas separadas. Admitir celdas nulas y formatos heterogéneos, con incidencias en vista previa.

### 4.2 Excepción obligatoria de CUD por periodo

- **OCTUBRE 2026:** **ignorar por completo la columna L/CUD durante la importación**, guardar `cud = NULL` en todas las filas de esta hoja, incluso cuando la celda contenga un valor. Motivo: el usuario indica que la columna posiblemente quedó desalineada al ordenar el Excel. Dejar constancia `cud_omitido_por_desalineacion_octubre` a nivel de lote; jamás adjudicar el CUD sospechoso a otro trabajador.
- **NOVIEMBRE 2026:** importar CUD tal como figura, conservándolo como texto. No reasignar ni inferir CUD faltantes.
- En nuevos archivos de periodos posteriores, usar CUD cuando exista y ofrecer configuración específica de la hoja en la vista previa, sin aplicar automáticamente la excepción de octubre a otras hojas.

### 4.3 Flujo seguro de importación

1. Subida XLSX **solo por usuarios autorizados** con límite de tamaño y validación de extensión/contenido; no ejecutar macros ni fórmulas.
2. Detectar hojas relevantes y mostrar selección de hoja(s) y periodo(s). No importar `OJO` como registros.
3. Analizar filas, mostrar previsualización (al menos primeras y todas las problemáticas), cantidades y alertas; opción de omitir incidencias o corregirlas antes de confirmar.
4. Mapear trabajadores/catálogos existentes por identificadores y normalización controlada; ante conflicto/homónimos o códigos inconsistentes, solicitar revisión, no enlazar automáticamente a persona equivocada.
5. Antes de insertar, detectar duplicados de manera **conservadora** por huella normalizada del registro + periodo + origen y avisar; duplicados posibles no deben destruir datos ni impedir registros legítimos distintos. Para reimportar el mismo archivo/hoja sin modificaciones, ofrecer omisión idempotente.
6. Confirmación transaccional (`transaction.atomic`), resumen y registro de incidencias, con posibilidad de deshacer un lote solo si no afectaría cambios posteriores, o mediante anulación auditada.
7. Conservar trazabilidad a lote, hoja/fila/ítem de origen, checksum, pero **no guardar el XLSX permanentemente** por defecto.
8. Los registros históricos no tienen fecha de alta administrativa verificable: no marcarlos automáticamente como tardíos solo porque se importan hoy.
9. No modificar fechas, horas, CUD o texto original sin advertir. Para campos faltantes de origen, permitir importación con estado/alerta `INCOMPLETO_LEGADO` en vez de inventar valores.

## 5. Funcionalidades por pantalla

### 5.1 Acceso

Página de inicio de sesión sin registro público. Sesión con salida y mensaje neutro de error. Control de acceso servidor, no solo ocultación de botones.

### 5.2 Consultas (pantalla principal tras ingresar)

- Buscador persistente por nombre parcial, DNI, CUD, observaciones; filtros independientes por fecha de movimiento (exacta o rango), periodo, tipo de documento, tipo de operación y estado/activo de trabajador cuando proceda.
- Paginación y orden descendente por fecha de movimiento o por último registro; orden estable por ID.
- Tabla compacta con columnas: fecha, trabajador, documento, operación, intervalo/horas relevante, periodo, CUD, acción Ver/Editar.
- Mostrar total de coincidencias y botón `Limpiar filtros`. Conservar filtros al ir a detalle y volver.
- Exportación XLSX **solo de resultados filtrados**, con encabezados claros, sin fórmulas ejecutables. Evitar CSV formula injection si se incorpora CSV.

### 5.3 Nueva justificación / editar

- Formulario vertical agrupado: trabajador (autocompletado y acceso a `Nuevo trabajador`), periodo, documento, operación, fecha de movimiento, fecha final condicional, salida/retorno, CUD, observaciones, fecha de recepción opcional.
- Autocompletado **en los tres**: trabajador, tipo documento, tipo operación. Permitir búsqueda por cualquier parte del texto. Evitar desplegables gigantes y evitar creación de operaciones improvisadas dentro de una entrada normal.
- Fecha final se exige si el catálogo lo indica; mostrar error contextual si falta. Si no se requiere, permitir ingresarla cuando tenga sentido.
- Mensaje discreto si periodo cerrado/procesado: `Este periodo está cerrado. El registro se añadirá al historial.` No bloquear.
- Guardar y `Guardar y registrar otro`; mostrar confirmación corta y específica. Validar servidor y cliente cuando convenga.

### 5.4 Trabajadores

Listado con búsqueda y filtro Activos/Inactivos/Todos; ficha con datos editables, estado y lista de justificaciones relacionadas. Alta con nombre obligatorio, DNI y área opcionales. No perder registros al cambiar de estado.

### 5.5 Vacaciones

Consulta dedicada de operaciones del grupo `VACACIONES`; buscar trabajador, fechas, periodo y subtipo. Mostrar inicio, fin, duración informativa (si calculable), documento y observaciones; detalle. No presentar `saldo restante` sin reglas oficialmente definidas.

### 5.6 Licencias sindicales

Consulta dedicada del grupo `SINDICAL`, inicialmente `Permiso Sindical` del Excel. Filtros equivalentes; no fusionar con vacaciones, no asumir consumo del saldo vacacional.

### 5.7 Periodos

Tabla de periodos, rangos, estado, cantidad de registros, fecha cierre/procesamiento. Crear/editar rangos y cambiar estado según roles. Desde un periodo procesado se puede ingresar un registro tardío, que queda identificado sin modificar el estado del periodo.

### 5.8 Importar / Exportar

Asistente en 3 pantallas funcionales **sin frases promocionales**: seleccionar archivo/hoja/periodo, revisar previsualización/incidencias, confirmar y ver resumen. Exportar filtros desde consultas y listados.

### 5.9 Configuración y usuarios

Catálogos separados de tipos de documento y operación, alta/edición/desactivación; regla de fecha final y grupo especial. Gestión de usuarios/roles exclusiva de administradores. Registro de auditoría legible para administradores.

## 6. Roles y permisos

- **Administrador:** usuarios, permisos, catálogos, trabajadores, periodos, justificaciones, importaciones/exportaciones, auditoría.
- **Operador:** consultar, registrar, editar, importar y exportar, alta/edición de trabajadores; no administrar usuarios/roles; cambios sensibles de catálogos/periodos restringidos según política elegida (por defecto solo administrador).
- **Consulta:** lectura y búsqueda; exportación si administrador habilita permiso específico; sin escritura.
- Django Groups + Permissions y validación en cada vista/endpoints. No registro público, no superusuario hardcodeado.
- Diseñar traspaso al siguiente encargado: otro administrador autorizado puede crear/desactivar cuentas y cambiar contraseña; documentar procedimiento. No utilizar cuenta personal del desarrollador como único administrador institucional.

## 7. Diseño visual y experiencia de uso

**Estética:** administración institucional discreta. Fondo claro blanco/gris suave, texto de alto contraste, un solo color de acento moderado (azul oscuro o verde sobrio), tipografía de sistema, bordes finos, espaciado consistente. Sin degradados llamativos, hero sections, animaciones decorativas, tarjetas gigantes, efectos glassmorphism, ilustraciones innecesarias o fondos estridentes.

**Regla de contenido:** usar etiquetas directas: `Consultas`, `Nueva justificación`, `Trabajadores`, `Vacaciones`, `Licencias sindicales`, `Periodos`, `Importar Excel`, `Catálogos`, `Usuarios`. **Prohibidos eslóganes y texto de marketing** como «La asistencia en tres pasos», «Fácil de usar», «Optimiza tu gestión», «Bienvenido al futuro», etc. No generar relleno explicativo en la pantalla de inicio.

**Distribución:** barra lateral compacta en escritorio, navegación móvil colapsable; barra superior con usuario y `Cerrar sesión`. La pantalla de consultas muestra título, búsqueda, filtros y tabla **sin dashboard decorativo como portada obligatoria**. Filtros prioritarios visibles y avanzados desplegables, botones claramente etiquetados. Formularios de una columna o dos solo en pantallas anchas, buen foco de teclado, errores junto a su campo, estados vacíos informativos. Tablas horizontales desplazables en móvil cuando sea necesario.

Accesibilidad mínima: labels asociadas, navegación por teclado, contraste WCAG AA cuando sea viable, no transmitir estados solo con color. Mantener nombres propios y datos largos legibles. Fechas `dd/mm/aaaa`, hora 24 h, confirmación para acciones destructivas y mensajes breves.

## 8. Validaciones y decisiones prudentes

- Campos de tipo DNI y CUD son texto; no convertir a enteros.
- El nombre es el único campo obligatorio para crear trabajador.
- En nuevo registro manual exigir trabajador, periodo, documento, operación y fecha de movimiento; fecha final según configuración del tipo. En importación legada permitir excepciones con incidencia y sin rellenar artificialmente.
- Puede haber varias justificaciones para una misma persona y fecha; no usar restricción única en `(trabajador, fecha)`.
- Fecha final = fecha inicio es legítima. No asumir duración laboral por días naturales.
- `fecha_recepcion` no sustituye `created_at` y la ausencia de aquella no supone que el documento llegó el día del movimiento.
- Cambios en nombres de catálogos no deben cambiar identidades/códigos históricos sin trazabilidad.
- La clasificación de operación por `grupo_especial` es configurable por admin para ampliar categorías futuras.
- Delimitar cuáles datos personales muestra el rol Consulta; aplicar mínimo privilegio.

## 9. Seguridad, privacidad y despliegue

- Variables de entorno `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`; ejemplo `.env.example` sin valores reales. Nunca versionar `.env`, `db.sqlite3`, XLSX reales, volcados o archivos con datos del personal.
- HTTPS, cookies seguras en producción, cabeceras de seguridad, evitar SQL dinámico y escapes inseguros de HTML. Permisos en servidor; evitar IDOR. Límites de carga de archivos y paginación.
- En Vercel: tratar filesystem como efímero; static files generados en build o servidos con configuración probada, no usarlo como repositorio de adjuntos. Documentar migraciones contra Neon y cómo ejecutarlas desde un ambiente autorizado, **no asumir que el build ejecuta migraciones de forma segura**.
- El proyecto debe poder ejecutarse localmente con SQLite y datos sintéticos antes de disponer de Neon.
- Copia de seguridad y restauración de PostgreSQL: documentar proceso operativo, responsabilidades y ensayo periódico; no prometer que exportar Excel equivale a backup íntegro.
- Como son datos laborales de entidad pública, **no desplegar información real en servicios de terceros sin autorización institucional** y revisión de medidas de protección de datos aplicables.

## 10. Pruebas y criterios de aceptación

Escribir pruebas automatizadas Django de modelos, formularios, permisos, importador y filtros, incluyendo:

1. Trabajador creado solo con nombre; DNI nulo; puede desactivarse y reactivarse conservando historial.
2. Búsqueda/autocompletado parcial de nombre y en ambos tipos; no seleccionar incorrectamente homónimos.
3. Crear justificación de periodo `PROCESADO` no cambia su estado y registra actor/fecha; avisar que se registra fuera de plazo cuando se conozca la fecha de captura.
4. Periodo de octubre 07/09–09/10 y noviembre desde 12/10 con fin sin definir; no derivar mes natural.
5. Operación con `requiere_fecha_final=True` rechaza alta manual sin fecha fin, acepta fin igual a inicio.
6. Importación octubre descarta **todos** los CUD, noviembre los conserva como texto, incluidos códigos alfanuméricos o con guiones.
7. Parseo Excel conserva DNI con ceros iniciales; no convierte `Papeleta de Permiso | 01` a código `1`.
8. Filas de horas incompletas, fecha de movimiento vacía y reglas no definidas producen incidencias, no valores inventados.
9. Reimportar archivo sin cambios no duplica los mismos registros; duplicados ambiguos requieren revisión.
10. Rol Consulta no altera registros ni invoca endpoints administrativos; Operador no modifica cuentas.
11. Filtros combinados por fecha, trabajador, periodo, CUD, documento y operación; exportación respeta resultados.
12. Vacaciones y sindical filtran por grupo especial, sin generar saldo administrativo imaginario.
13. Auditoría registra creador/editor y modificaciones críticas.
14. Cargar 511 filas de prueba sintéticas y verificar paginación y tiempos razonables (sin afirmar un SLA no medido).

**Definición de terminado de MVP:** las vistas anteriores operan de extremo a extremo, los tests pasan, `python manage.py check` pasa, las migraciones se aplican desde cero, interfaz coherente en escritorio/móvil, instrucciones claras de ejecución local, importador verificable con archivos de prueba ficticios, configuración preparada para PostgreSQL y sin credenciales ni información personal en el repositorio.

## 11. Implementación sugerida por fases

**Fase 1 — Cimientos:** inspección de repo, inicialización Django, settings por entorno, autenticación, roles, modelos, migraciones, catálogo y datos sintéticos.

**Fase 2 — Operación diaria:** diseño base, consultas, filtros, trabajadores y nueva/editar justificación, permisos, auditoría.

**Fase 3 — Históricos:** periodos, vacaciones y licencias sindicales, catálogos administrables, importación XLSX con previsualización y excepción CUD de octubre, exportación XLSX.

**Fase 4 — Calidad y despliegue:** pruebas, documentación de uso, README instalación/ejecución, `.env.example`, validación PostgreSQL/Neon y preparación Vercel sin publicar datos reales.

## 12. Entregables que debe producir Codex

- Código funcional Django con migraciones versionadas.
- Tests automatizados (incluidos fixtures sintéticos y prueba de importación XLSX).
- `README.md` con instrucciones precisas de ejecución, tests, migración y exportación.
- `.env.example` y `.gitignore` adecuados.
- `docs/MODELO_DE_DATOS.md`, `docs/IMPORTACION_EXCEL.md`, `docs/MANUAL_USUARIO.md` breves y actualizados al código implementado.
- Resumen final de cambios, comandos verificados, limitaciones reales y próximos pasos. No afirmar que algo está probado sin ejecutarlo.

## 13. Decisiones que **no** están confirmadas

No inventar ni ocultar: (a) fecha final del periodo noviembre; (b) reglas administrativas para descuentos de vacaciones/sindicales y medio día; (c) criterios exactos de cierre/procesamiento en sistema externo; (d) catálogo completo de códigos ajenos al Excel; (e) qué empleados tienen qué áreas o DNI cuando falta; (f) autorización de alojamiento de datos reales en servicios externos. Implementar comportamiento conservador, dejar configuración o notas explícitas y no frenar el MVP por estos puntos.

## 14. Ampliación autorizada: control de vacaciones (01/11/2026)

El responsable solicita incorporar el histórico y las asignaciones anuales del
control vacacional, permitir editar y cancelar/anular con auditoría, y visualizar
el resumen y detalle. Exportar general o por trabajador con las mismas dos hojas
y diseño del Excel de referencia. No usar las fichas YURI/JULCA/SALLUCA.
Asignaciones y habilitación explícitas; no todos los trabajadores tienen derecho
ni se conceden días automáticamente. Consumir primero los años más antiguos.
No crear saldos negativos ni ocultar las inconsistencias del histórico. El código
88 sigue sin regla confirmada: conservar cantidades originales con incidencia,
sin extrapolar una regla. Esta ampliación sustituye la exclusión anterior de
saldos solo para el control expresamente solicitado. Ver docs/CONTROL_VACACIONES.md.

Aclaración posterior del responsable: por ahora el control vacacional es
independiente y usa solo los datos del Excel. No sumar, sincronizar ni cruzar con
justificaciones o trabajadores de asistencias hasta una revisión posterior.
Las validaciones de saldo se limitan al control independiente.

Ajuste posterior de interfaz: quitar mensajes y requisitos de revisión individual,
permitir exportar directamente los datos del Excel, añadir búsqueda y acciones
por fila (editar y eliminar con iconos), y estructurar las tablas con un plugin
local. Eliminar es lógico y auditado. La exportación preserva los valores
históricos sin inventar correcciones para saldos inconsistentes.

## 15. Ajustes autorizados de consultas y acceso (02/11/2026)

Permitir excluir varios tipos de documento y de operación junto con los filtros
existentes, tanto en pantalla como en la exportación. Caso solicitado: consultar
23/10/2026 sin papeletas. Mantener selecciones al navegar y paginar.
Para el acceso se autoriza fotografía de Tacna y formulario a la derecha;
adaptar la disposición a móvil, conservar autenticación y mantener crédito de la foto.

Ajuste del 04/11/2026: usar como fondo del acceso la fotografía suministrada por
el responsable con desenfoque leve; sustituye la fotografía de terceros anterior.
Los documentos admiten selección múltiple de inclusión (unión) y exclusión.
Ordenar el detalle vacacional por fecha ascendente, usar inicio si falta fecha y
dejar al final los movimientos sin ninguna fecha. Los empates mantienen orden estable.

## 16. Formatos Word individuales de vacaciones

Generar Récord, Informe o ambos desde cada ficha, siguiendo solo los cuadros de
los Word del responsable. Seleccionar año por Del/Al, exclusivamente vigentes,
dividiendo los intervalos que cruzan diciembre y enero. El informe muestra números
de día por mes y lunes a domingo; cuenta los fines de semana dentro del intervalo.
Probar y entregar ejemplos locales antes de autorizar la publicación. No modificar
datos al generar. Véase docs/FORMATOS_VACACIONES.md.

## 17. Saldos negativos y formato integral autorizados el 09/11/2026

Permitir crear y agravar saldos negativos al registrar o editar movimientos y
asignaciones, conservando auditoría y validación de cantidades no negativas.
Esta instrucción sustituye la restricción de déficit de la sección 14.
Mostrar en Récord e Informe asignaciones, consumo, saldo acumulado actual y
exceso de días respecto a las asignaciones. Agregar un único Word integrado con
Récord e Informe por cada año registrado, incluyendo asignaciones y años
intermedios de los intervalos. Colocar al final observaciones sobre saldos,
intervalos incompletos, discrepancias, códigos pendientes y superposiciones.
Las incongruencias se documentan sin modificar los datos ni inventar repartos.
El responsable autoriza aplicar estos cambios tanto en Git como en producción.

## 18. Enlace de Consultas con el control vacacional autorizado el 09/11/2026

El responsable solicita verificar las vacaciones del periodo administrativo
Noviembre (inicio 12/10/2026) y descontar automáticamente nuevas vacaciones de
Consultas/Asistencias, tanto en registro web como en importación confirmada.
Esta instrucción sustituye la separación de módulos de la sección 14.
Vacaciones 05 descuenta días calendario inclusivos con fechas completas;
Vacaciones 1/2 Jornada 32 descuenta 0,5 para una única fecha. Intervalos ambiguos,
identidades inciertas y códigos sin regla se conservan pendientes, visibles.
Edición y anulación actualizan o retiran el mismo consumo, con auditoría y sin
duplicarlo. Nunca se crean asignaciones automáticas. Los saldos admiten negativos.
Conciliar únicamente el histórico de Noviembre solicitado, enlazando consumos
inequívocos existentes. El responsable elige expresamente conservar los ajustes,
suspensiones y anulaciones del control y señalar las diferencias para revisión.
No recalcular los históricos de Octubre ni reactivar ajustes conservados.

## 19. Régimen laboral y totales de formatos autorizados el 10/11/2026

Usar la clasificación por DNI del archivo «tipos de trabajadores.xlsx», columna
reg. Labor de Resumen. Añadir régimen laboral a trabajadores y cuentas de
vacaciones, visible, editable y filtrable. No confundirlo con el código Tipo.
«NO EXISTE» y las fichas ausentes de la clasificación quedan sin régimen
informado; no inferirlo por nombre, contrato ni asignaciones. Importar solo esta
clasificación, con previa, auditoría e idempotencia, sin reemplazar movimientos,
justificaciones ni derechos del Excel nuevo. Conservar ceros del DNI.
Ofrecer Excel agrupado por régimen, tanto en control vacacional como en Consultas,
con hojas separadas, totales aplicables y configuración de impresión A4 horizontal.
En los récords e informes, mantener la estructura del Word de referencia y añadir
sumas de días por mes y día de semana, totales horizontales y verticales y anual.
Las celdas calendario contienen fechas: no sumar sus números de día. Respetar
medias jornadas y cantidades declaradas. Cuando un intervalo no permite repartir
la cantidad sin inventar datos, mostrar la diferencia fuera de los totales
distribuidos y señalarla en observaciones tabulares con fechas y registros.
Conservar todos los años, los saldos negativos y los ajustes históricos aprobados.

## 20. Simplificación posterior de los formatos Word

El responsable solicita quitar por completo las observaciones al generar los
formatos y volver al diseño anterior, con una tabla sencilla de días por mes y
su suma. Esta instrucción sustituye las observaciones y matrices de días de
semana de las secciones 16, 17 y 19 únicamente en las descargas Word.
No incluir observaciones generales, incidencias ni columna de observaciones de
movimientos en récord, informe, ZIP o integrado. Conservar las incidencias en
la aplicación. Cabecera breve con identidad, régimen y saldo; récord con fechas,
días y periodo; informe con calendario de lunes a domingo. Ambos muestran una
tabla de dos columnas Mes / Días, meses con consumo y TOTAL. Conservar las
reglas de cálculo, los negativos y los datos originales; cantidades sin reparto
mensual fiable aparecen solo como «Sin mes definido» en la tabla numérica.

## 21. Sustento del movimiento en el récord

El responsable aclara que el récord sí debe conservar el sustento original del
movimiento. Añadir únicamente la columna Sustento / observación con el texto de
MovimientoVacacion.observaciones. Aplica al récord individual y a sus cuadros
dentro del ZIP y del integrado. Mantener el informe simple, sin esta columna,
y no recuperar secciones de incidencias ni observaciones generales. Conservar
la tabla mensual y los cálculos existentes.

Ampliación: incluir también las vacaciones de media jornada confirmadas como
0,5 días en récord, informe y sumas mensuales. Para esos registros de código 32
o legados 05 con 0,5, si falta Al se trata la fecha Del o Fecha registrada como
fecha única de la media jornada, sin modificar el dato original ni descontar
otra vez el consumo. No extrapolar esta regla a códigos desconocidos.

## 22. Simplificación visual del control vacacional (14/11/2026)

Quitar del resumen el bloque «Observaciones de enlace con Consultas» y de la
ficha los párrafos «Observación de Consultas, registro …» con su contenido.
Conservar los datos de enlace, sus ajustes y la sincronización. Sustituir el
párrafo de saldo negativo debajo del resumen por un icono de advertencia junto
a «Pendiente total», visible únicamente si el saldo es menor que cero.
Los cambios se revisan primero en local; publicar en producción solo después
de la revisión y autorización del responsable.

## 23. Descarga PDF y ejemplos visuales (local)

En Generar formato, ofrecer Tipo de archivo debajo de Formato: Word por
defecto y PDF. Ambos anuales entrega un ZIP del tipo elegido; integrado
conserva todos los años. El PDF usa los mismos cuadros y valores del Word.
Mostrar ejemplos ficticios del récord con sustento y del informe calendario
a la derecha en escritorio y debajo en pantallas pequeñas.

Aclaración: Formato ofrece únicamente Informe anual, Récord anual y Todos los
años. Retirar Ambos anuales y ZIP. La tercera entrada se llama Formato de
archivo y permite Word (por defecto) o PDF.

## 24. Notificaciones de vacaciones y logo (local)

Campana junto al usuario con el número de cuentas vacacionales no eliminadas
cuyo pendiente total es negativo. Desplegar nombre, pendiente total y enlace
a la ficha. Calcular en cada petición con asignaciones y consumos vigentes,
para retirar automáticamente las cuentas cuando su saldo alcance cero.
Solo usuarios con permiso de consulta del control pueden ver estos avisos.
Usar el PNG suministrado por el responsable como logo de la cabecera.

## 25. Tema visual local

Botón luna a la derecha de la campana en modo claro; al activarlo aplicar
modo oscuro a toda la interfaz y mostrar sol para volver al modo claro.
Guardar la elección en localStorage del navegador. Claro por defecto.
Conservar legibles tablas, formularios, navegación y notificaciones; los
formatos descargados conservan su presentación de impresión.

## 26. Saldo separado Ley 276 y eliminación permanente (local)

Solo DEC. LEG. 276 recibe 3 días de permiso por cada año con asignación
vacacional positiva. Se acumulan separados de las vacaciones normales.
Solo movimientos 09 vigentes consumen ese saldo: usar permiso_ley del Excel,
o cantidad explícita en días si falta la primera. Sin cantidad no descontar
ni inferir días por fechas. Los 09 nunca consumen vacaciones ordinarias.
Mostrar Ley 276 junto a Pendiente 2025 solo para ese régimen.
Permitir borrado físico de movimientos independientes con permiso delete,
versión vigente, motivo y confirmación ELIMINAR. Conservar auditoría.
No borrar movimientos enlazados unilateralmente ni fichas completas con esta
acción; conservar el procedimiento de origen y las anulaciones existentes.

## 27. Filtros de movimientos en la ficha (local, 15/11/2026)

Debajo de los saldos, filtrar por uno o varios años de la columna Periodo y
por un tipo de movimiento, o mostrar todos. Combinar ambos filtros.
El resumen superior conserva los saldos completos; el pie de la tabla cuenta
solo los registros y vacaciones descontadas de la selección. Conservar el
orden cronológico, los permisos, el tema oscuro y los datos originales.

## 28. Exportación con datos laborales (local)

En Resumen del Excel del control, insertar B Régimen laboral, C Condición,
D Fin de contrato; trasladar nombre a E y las columnas/formulas restantes.
Agregar fila para rotular K3 RDR 3015-2025 sobre el año 2025 (K4).
Importar solo clasificación laboral por DNI desde el nuevo Excel autorizado,
con previsualización y auditoría. No reemplazar vacaciones ni asignaciones.
Conservar BAJA/NO EXISTE como texto y fechas reales como fechas en la salida.

## 29. Todos los años según forma correcta (local)

Sustituir los récords repetidos del integrado por un único récord global,
con asignaciones, movimientos y sustento, subtotal por año, TOTAL y SALDO.
Después añadir informes por cada año con consumo fechable, en páginas nuevas,
con calendario y tabla mensual. Seguir el diseño de forma correcta.docx.
Excluir código 09 y días/saldo Ley 276 de todos los formatos y sus totales.
Conservar medias jornadas, negativos y cantidades sin inventar fechas. Los
movimientos sin fechas suficientes permanecen en el récord, no se inventan
calendarios. No modificar la BD al generar Word o PDF.

## 30. Total editable de Ley 276

Mostrar saldo disponible/total asignado, por ejemplo 6/12 días. Permitir
indicar un total manual no negativo, incluso cero, en Editar ficha. Por
defecto conservar cálculo automático de tres días por año con asignación
positiva. Guardar null para modo automático y cantidad para modo manual;
permitir volver al automático. Auditar cambios con motivo y versión vigente.
No mezclar Ley 276 con vacaciones ordinarias ni incluirla en los formatos.
Aplicar en local y producción por autorización del responsable.

## 31. LEY 276 y habilitación del control

Agregar LEY 276 al menú Vacaciones y licencias. Listar únicamente cuentas
DEC. LEG. 276, con buscador por nombre/DNI y totales, usados y restantes.
Detalle individual con registros 09; Excel general o individual con Resumen
y detalle, respetando búsqueda y permisos. Reutilizar cálculo automático y
manual existente. Mostrar estados y descontar solo registros vigentes.
Sustituir ojo en Control por switch habilitado/inhabilitado. POST con CSRF,
permiso de cambio, versión y auditoría; conservar historial y permitir reactivar.
Seguir listando inhabilitados identificados. Todos los Excel del control y
de Ley 276 excluyen fichas inhabilitadas; bloquear su descarga individual.
No inhabilitar automáticamente por textos de contrato ni modificar asistencias.
Excluir inhabilitados de avisos de saldo negativo. Publicar local/Git/producción.

Orden del menú Vacaciones y licencias: Control de vacaciones, Registros de
vacaciones, Licencias sindicales y LEY 276 al final, conservando permisos.

## 32. Resumen de vacaciones y nombres del listado

Retirar la tarjeta Ley 276 del resumen de Control de vacaciones; sus saldos
se consultan en el apartado exclusivo. Conservar cálculos y registros.
En el listado mostrar siempre el nombre actual de la ficha, aunque el origen
tenga sin_resumen. La procedencia histórica no oculta nombres ya corregidos.

## 33. Orden y gestión de evidencia en la ficha de vacaciones

Mostrar los movimientos del detalle del trabajador del más reciente al más
antiguo, usando la fecha de inicio si falta la fecha registrada. Mantener un
orden estable en los empates y dejar al final los movimientos sin fecha.
Permitir que quien puede subir evidencia también pueda reemplazarla o
eliminarla desde la ficha, con auditoría y confirmación para eliminar.
Eliminar el adjunto conserva el movimiento de vacaciones.

## 34. Regla vigente de Ley 276: solo cuenta el año en curso (21/12/2026)

Indicación de la jefatura: cada trabajador DEC. LEG. 276 dispone de 3 días de
permiso por Ley 276 al año, y el cálculo considera únicamente el año en curso.
Los años anteriores no se acumulan ni generan deuda o exceso en el año actual.
En la sección LEY 276 (listado, ficha y Excel):
- Días asignados: 3 por el año en curso.
- Días usados: suma de los movimientos 09 vigentes cuya fecha (inicio, si no
  fin, si no fecha del documento) cae en el año en curso. Anulados no cuentan.
- Días restantes: asignados menos usados. Los registros de otros años se
  muestran con descuento 0 para el año en curso.
El año cambia solo el 1 de enero (hora de Lima); no se requiere intervención.
Esta regla sustituye la acumulación por años con asignación (§26) y el total
manual (§30) en la sección LEY 276. El campo de total manual de Editar ficha
queda sin efecto en esa sección hasta que la jefatura decida si se retira.

Años en formularios: las opciones de periodo al agregar un movimiento van de 2024
al año en curso y se amplían solas el 1 de enero. El CUD del memorándum se
antepone con el año del documento y el código 00310 (p. ej. 2027 + 00310); un
CUD que ya empieza con cuatro dígitos y 00310 no se vuelve a prefijar.

## Nueva justificación: captura rápida (diciembre 2026)

Sustituye lo indicado en 3.4, 5.2 y 8 sobre elegir el periodo a mano en el alta
y la edición. No cambia la importación de Excel ni los filtros de Consultas.

- Trabajador y operación son un solo campo: al escribir se muestran las
  coincidencias y hay que elegir una. Cambiar el texto anula lo elegido.
- El tipo de documento se elige con botones de selección única, por código.
- El periodo no se pide. Se asigna el que contiene la fecha de movimiento; si
  ninguno la contiene, el último iniciado antes (o el primero registrado) y se
  anota en la auditoría. Al editar se conserva, salvo que cambie la fecha y
  quede fuera de su rango.

## Edición en el control de registros que vienen de Consultas (diciembre 2026)

Editar y Eliminar en la ficha de vacaciones funcionan igual para los movimientos
propios y para los que vienen de Consultas o Excel, sin pasar por otra pantalla.
En los segundos se guarda la justificación y la sincronización actualiza el
consumo, en una sola transacción y con auditoría y motivo. Los días se calculan
por fechas. Desde Estado se anula o se reactiva, con permiso de anular. No se
borran permanentemente. Si el registro ya no es de vacaciones, se corrige en
Consultas.

## Importar Excel simplificado (diciembre 2026)

Sustituye en 4.3 y 5.8 la elección de periodo, filas y columnas, y la revisión
fila por fila. Se mantiene revisar antes de guardar, la auditoría y poder deshacer.

- Solo se pide el archivo. Los títulos se detectan en las primeras filas; las
  opciones de filas y columnas aparecen únicamente si no se reconocen.
- El periodo no se pide: cada registro usa el que contiene su fecha, igual que en
  Nueva justificación. Sin fecha, el del último movimiento del archivo. El corte
  histórico de octubre de 2026 sigue sin importar CUD.
- La hoja solo se pregunta si hay varias con registros.
- Se separan los que se guardarán, los ya registrados y los que hay que decidir.
  Una persona o un tipo dudoso se decide una vez para todas sus filas.
- Ya registrado: misma persona, documento, operación, fechas y horas. Dos salidas
  del mismo día con horas distintas son registros distintos. Si es parecido, se pregunta.
- Las fechas faltantes o inválidas se completan en pantalla y el dato original
  queda en las incidencias. Nunca se rellenan solas.
- Guardar aplica lo visible en pantalla, solo si nada cambió desde que se mostró.
