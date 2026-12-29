# Manual — maestros, justificaciones y consultas

## Acceso y navegación

Entrar en `/ingresar/` con una cuenta activa y permisos. La interfaz propia no
requiere acceso a Django Admin (`is_staff`). No existe registro público. La
portada es Consultas; si su cuenta carece de ese permiso,
se abre el primer maestro que pueda consultar. Cerrar sesión desde la cabecera.
En móvil, pulsar Menú para plegar o desplegar la navegación.

Rutas: `/trabajadores/`, `/catalogos/documentos/`, `/catalogos/operaciones/` y
`/periodos/`. Cada listado ofrece búsqueda, estado, total y páginas de 25 filas.
Buscar aplica los filtros; Limpiar filtros los elimina. Ver abre la ficha; Volver,
Editar y Cancelar conservan los filtros y la página del listado. Las tablas se
desplazan horizontalmente en pantallas pequeñas.

## Trabajadores

Buscar por fragmento de nombre, DNI o área; el nombre se busca sin distinguir
tildes o mayúsculas. Filtrar Activos/Inactivos/Todos. Nuevo trabajador necesita
solo nombre; DNI textual de ocho dígitos y área son opcionales. Si hay coincidencias
normalizadas o de DNI, revisar si corresponde reactivar una ficha existente.
La confirmación permite registrar homónimos legítimos sin fusionarlos.

Editar Activo permite desactivar o reactivar, manteniendo ID e historial. No hay
borrado físico desde estas pantallas. La ficha muestra datos y cantidad de
justificaciones; el detalle del historial requiere `view_justificacion`, incluido por defecto para Operador/Consulta al preparar los roles de fase 3.

## Catálogos

Tipos de documento y operación se administran por separado. Buscar por fragmento
de nombre sin tildes/mayúsculas o por código; filtrar por Activos/Inactivos/Todos.
Administrador crea, edita y desactiva; Operador y Consulta solo leen.
Los códigos son texto: conservar, por ejemplo, `01`.

En operaciones, Desconocido significa que la regla de fecha final está pendiente
de revisión; no equivale a No. Seleccionar Sí/No únicamente después de revisar la
fuente. El grupo especial clasifica vacaciones/licencias sindicales, sin calcular
saldos. No se inventan códigos ni reglas a partir de datos faltantes.

## Periodos

Buscar por título/notas y filtrar Abierto/Cerrado/Procesado. El listado muestra
rangos, cantidad total de registros y fechas de cierre/procesamiento.
Administrador crea y edita; los demás roles consultan.

Usar fechas reales del corte administrativo, no meses naturales. El fin puede
quedar vacío y se muestra Sin definir. Fechas invertidas generan error. Si hay
solapamiento, revisar, explicar en Notas y marcar la autorización. El formulario
no adivina ni ajusta fechas.

Cambiar Estado y guardar captura fecha de cierre/procesamiento desde el servidor;
no son campos editables. Al reabrir se conservan las fechas históricas, como en
fase 1. La transición y su autor quedan en auditoría. El estado de un periodo no
cambia por añadir justificaciones; el alta admite periodos cerrados y procesados sin reabrirlos.

## Guardado, permisos y auditoría

Guardar valida en servidor y muestra confirmación. Los errores mantienen los datos
ingresados y señalan campos concretos. Si otra sesión guardó la ficha desde que se
abrió el formulario, se avisa y se evita reemplazarla: recargar y revisar antes de
volver a editar. Guardado y auditoría son una sola transacción.

Consulta no escribe; Operador crea/edita trabajadores y justificaciones;
Administrador gestiona maestros y puede anular justificaciones. Las rutas comprueban permisos aun si se invocan directamente. Usuarios,
grupos y auditoría permanecen en `/admin/`, con los requisitos de acceso de fase 1.
Importación/exportación están disponibles para cuentas autorizadas. La aplicación está en servicio en
https://asistencias-app-dret.vercel.app con Vercel y Neon, según confirmación del
responsable del 29/10/2026. El mantenimiento se detalla en MANTENIMIENTO.md.

## Consultas

`/consultas/` muestra resultados con 25 filas por página. La búsqueda general admite
fragmentos de nombre, DNI, CUD y observaciones. Los nombres se buscan sin distinguir
tildes o mayúsculas. Periodo y fecha exacta están a la vista; Más filtros contiene
rango de movimiento, DNI, documento, operación, CUD y estados. Los filtros se
combinan con AND. Fechas inválidas o rango invertido muestran errores y no devuelven
toda la base silenciosamente. Limpiar filtros vuelve al listado sin criterios.

El orden predeterminado es fecha de movimiento descendente, ID descendente como
desempate y fechas faltantes al final. También puede ordenar por última captura.
Se muestran las vigentes por defecto; Anuladas/Todos permite consultar el historial.
Ver abre el detalle. Volver, Editar y Cancelar conservan filtros y página.

## Nueva justificación

En `/justificaciones/nueva/`, seleccionar trabajador, periodo, documento y operación.
Escribir un fragmento en cada buscador actualiza hasta 20 opciones. Seleccionar
explícitamente la ficha por ID y revisar DNI/estado, especialmente si hay homónimos.
No se elige la primera coincidencia automáticamente. Activos aparecen primero;
los trabajadores inactivos siguen disponibles. Si faltan opciones, afinar el texto.
Nuevo trabajador abre otra pestaña; volver y buscar su ficha después de guardarla.
Sin JavaScript, escribir los términos y pulsar Actualizar opciones antes de elegir.

En altas manuales se exige fecha de movimiento. La fecha final es obligatoria solo
si la operación lo indica y puede ser igual al inicio. Una regla pendiente debe
ser revisada por Administrador antes de dar de alta: no se convierte en No.
No se crean documentos u operaciones improvisados desde este formulario.
Los catálogos inactivos sirven para buscar históricos y pueden mantenerse en una
edición existente; no se asignan a nuevas justificaciones.

Salida y retorno son opcionales e independientes; se admiten en papeletas y otros
documentos. Las horas inválidas se rechazan. Una hora aislada o retorno anterior
genera un aviso informativo sin inventar el valor faltante ni presumir un turno.
CUD es opcional, textual, sin unicidad global y conserva ceros/guiones/formato.
Fecha de recepción es opcional y distinta de movimiento, final y captura.

El periodo no se pide: se asigna según la fecha de movimiento. Si ninguno la contiene,
se usa el anterior más cercano y queda en la auditoría. Si está cerrado/procesado, se
avisa y se guarda sin reabrirlo. En registros Excel la tardanza es Importado / sin
determinar.

Guardar abre el detalle; Guardar y registrar otro abre una nueva entrada. Fechas y
usuario de captura se asignan en servidor. No representan aprobación administrativa.

## Edición, auditoría y anulación

Editar exige motivo de corrección y mantiene creador, captura, fuente y origen.
Los registros históricos incompletos conservan sus excepciones; no se fabrican fechas.
La edición desactualizada se rechaza. Administradores ven en el detalle el historial
de campos anteriores/nuevos y los motivos; Operador/Consulta no ven la auditoría.

Anular requiere permiso específico, motivo y confirmación en una pantalla separada.
Conserva el registro, actor, fecha y motivo; no se borra ni se edita una ficha anulada.
No se incluye restauración. Vacaciones muestran únicamente duración calendaria
informativa si inicio/fin se conocen; no calculan saldos ni descuentos oficiales.

## Vacaciones y Licencias sindicales

Abrir la sección desde el menú. Los resultados se limitan por el grupo especial de
la operación, no por su nombre literal; no se copian registros a otras tablas.
Buscar trabajador/DNI/periodo/fechas; en Más filtros están los rangos de fecha final,
subtipo de operación y otros criterios. Ver registro original abre su detalle.
Los días son calendario e inclusivos: inicio y fin iguales cuentan 1; sin fechas
válidas se muestra Sin determinar. No son saldo, días hábiles ni descuentos oficiales,
incluso para Vacaciones 1/2 Jornada.

## Importar Excel

1. Entrar en Importar Excel, elegir o arrastrar el archivo .xlsx y pulsar Continuar.
   Si tiene varias hojas con registros, elegir una.
2. Revisar. Arriba se ve cuántos registros se guardarán, cuántos ya estaban y cuántos
   faltan decidir. En Por decidir, elegir la persona o completar la fecha que falta.
3. Pulsar Guardar. Con Guardar solo los listos, lo que falta decidir queda fuera.

El periodo se asigna solo según la fecha. Un registro que ya existe no se repite.
Para corregir un error de carga, un administrador puede usar Deshacer esta subida en
el resumen, si ningún registro se modificó después.

## Exportar Excel

Desde Consultas, Vacaciones, Licencias sindicales o Periodos, aplicar filtros y
pulsar Exportar Excel. La descarga abarca todas las coincidencias y mantiene fechas,
horas y códigos textuales. Un filtro inválido devuelve solo encabezados; corregirlo
en el listado antes de descargar. No es copia de seguridad íntegra de la aplicación.

Administrador/Operador exportan por defecto. Consulta necesita habilitación expresa
del permiso de exportación y lectura del módulo. La lectura sola no autoriza la
descarga; importación y anulación también se validan en servidor.

## Excluir documentos y operaciones en consultas

En «Más filtros», marcar uno o varios elementos de «Excluir tipos de documento»
o «Excluir tipos de operación». Por ejemplo, fecha exacta 23/10/2026 y exclusión
de «Papeleta de Permiso | 01» muestra los demás documentos de ese día. Los campos
«Mostrar tipos de documento» permite marcar varios tipos (por ejemplo, Otros y
Memorandum); se muestran registros de cualquiera de ellos. Sin marcar, se muestran
todos. «Tipo de operación» permite incluir un tipo concreto; las exclusiones se
aplican además de esas selecciones. Incluir y excluir
el mismo tipo produce cero coincidencias. La selección se conserva al paginar,
abrir registros y exportar Excel. «Limpiar filtros» elimina ambas selecciones.

## Límites del alojamiento

En la preparación para Vercel se limita la carga XLSX a 4 MB. Si aparece
«Tamaño excedido», dividir el archivo o reducir los resultados con filtros y
volver a intentar. La exportación no se trunca. En desarrollo fuera de Vercel
se conserva el límite de 10 MiB. Migraciones y respaldos corresponden al
responsable de operación, según DESPLIEGUE.md y RESPALDOS.md.
