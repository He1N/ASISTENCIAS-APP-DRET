# Importación y exportación XLSX — fase 4

## Fuente y alcance verificable

Implementado según ESPECIFICACION.md y las instrucciones de fase 4. No está el
workbook institucional real ni asistencias_instructions.txt en el repositorio.
Se usaron exclusivamente XLSX sintéticos; **no se afirma validación del Excel real**.
Se deben cotejar encabezados, formatos, filas y catálogo completo OJO con la fuente
autorizada antes de una migración institucional. No se inventan códigos o reglas.

## Lectura y límites

Dependencias fijadas: openpyxl y defusedxml. Solo XLSX, máximo 10 MiB comprimidos fuera de Vercel (4 MB en Vercel),
50 MB descomprimidos, 2000 entradas ZIP, 12 hojas de registros, 5000 filas no vacías
en total y 20000 filas inspeccionadas por hoja. Se rechazan macros y fórmulas en
campos importados; nunca se evalúan ni se consulta una caché de fórmula. OJO se
excluye. Las hojas sin encabezados identificables se informan y no son seleccionables.

Los títulos se detectan solos en las primeras 20 filas, en una o dos líneas
(«Tipo» sobre «Documento», «Salida» sobre «Hora»/«Minuto»), y las columnas pueden
cambiar de posición. Si no se reconocen, la pantalla permite indicar filas y letras
de columna A–BL. Los campos ajenos no se importan.

El nombre/DNI se divide por el último `|`; DNI plausible son ocho dígitos textuales.
Si no es plausible, se conserva el texto completo como nombre y se advierte. Los
catálogos se separan como Nombre | código. Un código numérico con formato 000...
se conserva con ese relleno; no se pueden recuperar ceros que la fuente ya perdió.
Fechas nativas, seriales Excel (época del workbook incluida), ISO y dd/mm/aaaa se
interpretan como fechas. Horas válidas se conservan; componentes parciales o inválidos
no se completan: generan error de fila y requieren corregir u omitir la fuente.

## Excepción CUD

Se identifica el periodo administrativo por su corte exacto 07/09/2026–09/10/2026,
no por el mes de movimiento, por ID numérico ni solo por el nombre de la hoja.
Todos sus CUD se eliminan de la previa seleccionada y se insertan NULL. La regla
`cud_omitido_por_desalineacion_octubre` queda en el lote. No se modifican fichas
existentes. Los demás periodos conservan el CUD; no se infieren códigos faltantes.
Una papeleta puede mantener CUD si la fuente lo indica, conforme a la especificación.

## Revisión e integridad

Solo se pide el archivo. La hoja se pregunta únicamente si hay varias. No se conserva
el XLSX. El periodo no se pide: cada registro usa el que contiene su fecha y el lote
queda en el del último movimiento.

La revisión separa los registros que se guardarán, los ya registrados y los que hay
que decidir. No une homónimos ni conflictos automáticamente: se elige la ficha una
vez por cada nombre dudoso y vale para todas sus filas. La única excepción es el mismo
DNI con una letra dañada al exportar (Ñ como «?» o «¥»). Una asignación distinta del
texto deja incidencia con el valor original.

Las fechas faltantes o inválidas se completan en pantalla; nunca se rellenan solas y el
dato original queda como incidencia. Horas incompletas y fórmulas se corrigen en el Excel.

Ya registrado significa misma persona, documento, operación, fechas y horas, y no se
repite. Si es parecido, se pregunta. Horas distintas el mismo día son otro registro.

Guardar aplica lo que se ve en pantalla solo si la revisión, los catálogos y los
registros no cambiaron desde que se mostró. Si queda algo por decidir, no guarda, salvo
que se elija guardar solo los listos. Escritura, fichas nuevas, incidencias y auditoría
van en una transacción.

El mismo SHA-256 + hoja + periodo es idempotente. Volver a guardar un workbook puede
cambiar sus bytes aunque las celdas sean iguales: en ese caso se revisan duplicados
por registro. Un lote anulado tampoco se reimporta silenciosamente. Un lote cancelado
puede volverse a cargar por su dueño si no creó registros. No hay restauración de
anulados. Anular un lote confirmado exige motivo y permiso, y se rechaza si alguna
ficha tuvo modificaciones posteriores; se puede anular individualmente después de revisar.

## Privacidad y permisos

La previa solo es accesible al dueño o a Administrador con permiso de lote. Importar
requiere importar_excel + add/view_justificacion; crear trabajadores exige además
add_trabajador. Operador/Administrador reciben la política mediante preparar_roles.
Consulta no importa ni exporta por defecto. Las descargas necesitan exportar_resultados
y lectura del módulo; habilitar lectura no otorga exportación.

JSON de previsualización caduca en 24 h y se purga al confirmar/cancelar o al abrir
una revisión caducada. Programar en la operación futura (no se configura despliegue):

```bash
python manage.py purgar_previsualizaciones
```

Las incidencias y auditoría quedan con acceso controlado. No registrar datos en logs,
no publicar archivos, volcados ni libros reales. No probar este flujo sobre datos
institucionales sin fuente/copia verificable y revisión autorizada.

## Exportación

Consultas, Vacaciones y Licencias usan el mismo filtrado ORM que sus listas;
Periodos comparte su filtro con la pantalla de maestros. Se exportan todas las
coincidencias, no solo la página actual. Fechas/horas son celdas tipadas con formato
local y códigos/DNI/CUD son texto. Los textos se fuerzan a tipo string de XLSX,
incluso si empiezan con =, +, -, @ o tabuladores; no se crean fórmulas ejecutables.
La respuesta privada sin caché transmite un archivo temporal que se cierra al
terminar la descarga. No conserva exportaciones como documentos permanentes.
Exportar no equivale a un backup de base de datos.

## Alojamiento — fase 5

En Vercel el máximo del XLSX es 4.000.000 bytes; cuerpo HTTP hasta 4.250.000 bytes
y respuestas hasta 4.000.000 bytes. Se valida también en parser, fuera del
formulario. Una previa o descarga excesiva devuelve 413 en español; no se recorta
el contenido ni se descarga un XLSX parcial. Dividir fuentes grandes y aplicar
filtros a las exportaciones. El proveedor puede rechazar cargas mayores antes de
Django. No hay adjuntos persistentes ni almacenamiento externo incorporado.
Ver DESPLIEGUE.md para duración de función y límites del ensayo local.
