"""Previsualización revisable y confirmación transaccional de históricos."""
import hashlib
import json
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .audit import registrar
from .models import (Trabajador, TipoDocumento, TipoOperacion, Justificacion,
                     LoteImportacion, IncidenciaImportacion, HistorialCambio, PeriodoAsistencia, normalizar)
from .justificacion_forms import periodo_para
from .xlsx_parser import fecha as leer_fecha, transformar

ESTADOS_FINALES = ('CONFIRMADO', 'ANULADO')


class ErrorImportacion(ValueError):
    pass


def octubre_historico(periodo):
    # Identifica el corte administrativo: no usa el mes del movimiento.
    return periodo.fecha_inicio == date(2026, 9, 7) and periodo.fecha_fin == date(2026, 10, 9)


def vigente(lote):
    expira = lote.datos_temporales.get('expira')
    if expira and datetime.fromisoformat(expira) > timezone.now():
        return True
    return False


def crear_borrador(parsed, nombre, periodo, user):
    """Sin periodo explícito se usa el que corresponde a las fechas del archivo."""
    automatico = periodo is None
    periodo = periodo or periodo_para(timezone.localdate())
    if periodo is None:
        raise ErrorImportacion('No hay periodos registrados. Cree uno en Gestión > Periodos.')
    return LoteImportacion.objects.create(archivo_nombre=nombre[:255], checksum=parsed['checksum'],
        periodo=periodo, usuario=user, hoja='PENDIENTE-' + uuid.uuid4().hex,
        estado='SELECCION', datos_temporales={'hojas': parsed['hojas'], 'periodo_automatico': automatico,
            'expira': (timezone.now() + timedelta(hours=24)).isoformat()})


def periodo_de_filas(filas):
    fechas = []
    for fila in filas:
        try:
            valor = leer_fecha(fila['raw'].get('movimiento'))
        except (ValueError, OverflowError):
            continue
        if valor:
            fechas.append(date.fromisoformat(valor))
    return periodo_para(max(fechas)) if fechas else None


@transaction.atomic
def seleccionar_hoja(lote_id, hoja, conservar_cud=True):
    lote = LoteImportacion.objects.select_for_update().get(pk=lote_id)
    if lote.estado != 'SELECCION' or not vigente(lote):
        raise ErrorImportacion('La selección ya no está disponible. Vuelva a cargar el archivo.')
    source = lote.datos_temporales.get('hojas', {}).get(hoja)
    if not source or not source.get('filas'):
        raise ErrorImportacion('Seleccione una hoja de registros válida.')
    if lote.datos_temporales.get('periodo_automatico'):
        lote.periodo = periodo_de_filas(source['filas']) or lote.periodo
    lote.periodo = PeriodoAsistencia.objects.select_for_update().get(pk=lote.periodo_id)
    anterior = LoteImportacion.objects.filter(checksum=lote.checksum, hoja=hoja, periodo=lote.periodo).exclude(pk=lote.pk).first()
    if anterior:
        expira = lote.datos_temporales['expira']
        lote.estado = 'CANCELADO'; lote.datos_temporales = {}; lote.save()
        if anterior.usuario_id != lote.usuario_id or anterior.estado in ESTADOS_FINALES or anterior.justificacion_set.exists():
            return anterior
        if anterior.estado == 'PREVIA' and vigente(anterior):
            return anterior
        lote = anterior
        lote.fecha = timezone.now()
        lote.datos_temporales = {'expira': expira}
    omitir = octubre_historico(lote.periodo) or not conservar_cud
    lote.hoja, lote.estado = hoja, 'PREVIA'
    lote.total_leidos = len(source['filas'])
    lote.reglas_aplicadas = ['cud_omitido_por_desalineacion_octubre'] if octubre_historico(lote.periodo) else ([] if conservar_cud else ['cud_omitido_por_seleccion'])
    # Descartar completamente CUD de octubre también de los datos de la previa.
    if omitir:
        for fila in source['filas']:
            fila['raw'].pop('cud', None)
    lote.datos_temporales = {'filas': source['filas'], 'mapeo': source['mapeo'],
        'expira': lote.datos_temporales['expira'], 'resoluciones': {}, 'omitir_cud': omitir,
        'revision': uuid.uuid4().hex}
    lote.save()
    return lote


def representar(obj):
    if isinstance(obj, Trabajador):
        label = f'{obj.apellidos_nombres} · {"DNI " + obj.dni if obj.dni else "sin DNI, ficha " + str(obj.pk)}'
    else:
        label = obj.nombre + (f' · código {obj.codigo_externo}' if obj.codigo_externo else '')
    return {'id': str(obj.pk), 'label': label + (' · Inactivo' if not obj.activo else ''),
            'version': obj.updated_at.isoformat()}


def clave_origen(fila, campo):
    """Identifica el mismo texto del Excel para decidir una vez y no fila por fila."""
    return hashlib.sha256(normalizar(str(fila['raw'].get(campo))).encode()).hexdigest()[:12]


def firma(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


CAMPOS_FICHA = (('trabajador', Trabajador), ('documento', TipoDocumento), ('operacion', TipoOperacion))
PREGUNTAS = {'trabajador': 'No coincide exactamente con una sola persona registrada.',
             'documento': 'Este tipo de documento no está en el catálogo.',
             'operacion': 'Este tipo de operación no está en el catálogo.'}


class Referencias:
    """Consulta una sola vez lo que se compara con todas las filas del archivo."""
    def __init__(self, valores, resoluciones):
        self.fichas = {model: {} for _, model in CAMPOS_FICHA}
        elegidos = {c['trabajador'] for c in resoluciones.values() if str(c.get('trabajador', '')).isdigit()}
        trabajadores = Trabajador.objects.filter(Q(nombre_busqueda__in={normalizar(v['nombre']) for v in valores})
            | Q(dni__in={v['dni'] for v in valores if v['dni']}) | Q(pk__in=elegidos)).order_by('-activo', 'pk')
        for model, objetos in ((Trabajador, trabajadores), (TipoDocumento, TipoDocumento.objects.order_by('-activo', 'pk')),
                               (TipoOperacion, TipoOperacion.objects.order_by('-activo', 'pk'))):
            self.fichas[model] = {str(o.pk): o for o in objetos}
        self.periodos = list(PeriodoAsistencia.objects.order_by('-fecha_inicio', '-pk'))
        self.registros = defaultdict(list)
        for j in Justificacion.objects.filter(trabajador_id__in=list(self.fichas[Trabajador])).order_by('pk').values(
                'pk', 'trabajador_id', 'tipo_documento_id', 'tipo_operacion_id', 'fecha_movimiento',
                'fecha_final', 'hora_salida', 'hora_retorno'):
            self.registros[(j['trabajador_id'], j['fecha_movimiento'])].append(j)

    def candidatos(self, model, nombre, codigo):
        campo = 'dni' if model is Trabajador else 'codigo_externo'
        buscado = normalizar(nombre)
        return [o for o in self.fichas[model].values()
                if o.nombre_busqueda == buscado or (codigo and getattr(o, campo) == codigo)][:50]


def mismo_nombre_danado(a, b):
    """Mismo nombre salvo letras que algún sistema dañó al exportar (Ñ como «?» o «¥»)."""
    a, b = normalizar(a), normalizar(b)
    return len(a) == len(b) and all(x == y or not ('a' <= x <= 'z' or x == ' ') or not ('a' <= y <= 'z' or y == ' ')
                                    for x, y in zip(a, b))


def comparar_existentes(refs, trabajador, documento, operacion, v):
    """Devuelve (idénticos, parecidos) ya registrados para esa persona y fecha.

    Dos salidas del mismo día con horas distintas son registros legítimos.
    """
    fecha = date.fromisoformat(v['fecha_movimiento']) if v['fecha_movimiento'] else None
    final = date.fromisoformat(v['fecha_final']) if v['fecha_final'] else None
    horas = tuple(time.fromisoformat(v[k]) if v[k] else None for k in ('hora_salida', 'hora_retorno'))
    iguales, parecidos = [], []
    for j in refs.registros.get((trabajador.pk, fecha), []):
        if j['tipo_operacion_id'] != operacion.pk:
            continue
        otras = (j['hora_salida'], j['hora_retorno'])
        if j['tipo_documento_id'] == documento.pk and otras == horas and j['fecha_final'] == final:
            iguales.append(j['pk'])
        elif otras == horas or not any(otras) or not any(horas):
            parecidos.append(j['pk'])
    return iguales, parecidos


def aplicar_fechas(v, choices):
    """Fechas que la persona completó en la revisión; el dato original queda en la incidencia."""
    cambio = False
    for clave, destino, campo in (('inicio', 'fecha_movimiento', 'movimiento'), ('final', 'fecha_final', 'final')):
        if not choices.get(clave):
            continue
        try:
            nueva = date.fromisoformat(choices[clave]).isoformat()
        except ValueError:
            continue
        original = next((i['original'] for i in v['issues'] if i['campo'] == campo and i['original']), v[destino] or 'vacío')
        v['issues'] = [i for i in v['issues'] if i['campo'] != campo]
        v['issues'].append({'campo': campo, 'mensaje': 'Fecha indicada en la revisión.', 'severidad': 'ALERTA', 'original': original})
        v[destino] = nueva
        cambio = True
    if cambio and v['fecha_movimiento'] and v['fecha_final']:
        v['issues'] = [i for i in v['issues'] if 'anterior al inicio' not in i['mensaje']]
        if v['fecha_final'] < v['fecha_movimiento']:
            v['issues'].append({'campo': 'final', 'mensaje': 'La fecha final es anterior al inicio.', 'severidad': 'ERROR', 'original': v['fecha_final']})


def preparar_plan(lote, resoluciones=None, permitir_incompletos=False):
    if lote.estado != 'PREVIA' or not vigente(lote):
        raise ErrorImportacion('La revisión caducó o ya fue guardada. Vuelva a subir el archivo.')
    resoluciones = resoluciones if resoluciones is not None else lote.datos_temporales.get('resoluciones', {})
    origen = lote.datos_temporales['filas']
    valores = [transformar(row, lote.datos_temporales['omitir_cud']) for row in origen]
    refs = Referencias(valores, resoluciones)
    hoy = timezone.localdate()
    filas, fingerprints, grupos = [], set(), {}
    total = {'listas': 0, 'omitidas': 0, 'duplicadas': 0, 'errores': 0, 'incompletas': 0, 'registradas': 0, 'revisar': 0}
    for row, v in zip(origen, valores):
        rownum = row['fila']; choices = resoluciones.get(str(rownum), {})
        aplicar_fechas(v, choices)
        issues = v['issues']
        problemas = [{'tipo': 'archivo', 'texto': i['mensaje'], 'original': i['original']} for i in issues
                     if i['severidad'] == 'ERROR' and i['campo'] not in ('movimiento', 'final')]
        selected = {}
        for key, model in CAMPOS_FICHA:
            data = {'nombre': v['nombre'], 'codigo': v['dni']} if key == 'trabajador' else v[key]
            campo_codigo = 'dni' if key == 'trabajador' else 'codigo_externo'
            def exacto(obj):
                if key == 'trabajador' and data['codigo'] and obj.dni == data['codigo'] and mismo_nombre_danado(obj.nombre_busqueda, data['nombre']):
                    return True  # Con el mismo DNI, una Ñ dañada no hace a otra persona.
                return obj.nombre_busqueda == normalizar(data['nombre']) and (not data['codigo'] or getattr(obj, campo_codigo) == data['codigo'])
            options = refs.candidatos(model, data['nombre'], data['codigo'])
            elegido = choices.get(key)
            if elegido == 'nuevo' and key == 'trabajador':
                # La elección explícita autoriza otro homónimo, nunca fusiona fichas.
                selected[key] = 'nuevo'
            elif elegido and str(elegido).isdigit():
                obj = refs.fichas[model].get(str(elegido))
                if obj:
                    selected[key] = obj
                    if not exacto(obj):
                        original = {'nombre': v['nombre'], 'dni': v['dni']} if key == 'trabajador' else v[key]
                        issues.append({'campo': key, 'mensaje': 'Se asignó una ficha distinta del texto del Excel.', 'severidad': 'ALERTA', 'original': json.dumps(original, ensure_ascii=False)[:250]})
            elif not elegido:
                exactos = [o for o in options if exacto(o)]
                if len(options) == 1 and len(exactos) == 1:
                    selected[key] = exactos[0]
                elif key == 'trabajador' and not options and v['nombre'].strip():
                    selected[key] = 'nuevo'
            if key not in selected:
                issues.append({'campo': key, 'mensaje': PREGUNTAS[key], 'severidad': 'ERROR', 'original': ''})
            if (key not in selected or elegido) and data['nombre'].strip():
                clave = f'{key}_{clave_origen(row, key)}'
                if clave not in grupos:
                    lista = options if options else ([] if key == 'trabajador' else [o for o in refs.fichas[model].values() if o.activo])
                    grupos[clave] = {'clave': clave, 'campo': key, 'nombre': data['nombre'].strip(), 'codigo': data['codigo'] or '',
                        'texto': PREGUNTAS[key], 'opciones': [representar(o) for o in lista], 'filas': [],
                        'elegido': '' if key not in selected else 'nuevo' if selected[key] == 'nuevo' else str(selected[key].pk)}
                grupos[clave]['filas'].append(rownum)
            elif key not in selected and not data['nombre'].strip() and key != 'trabajador':
                problemas.append({'tipo': 'archivo', 'texto': f'Falta el tipo de {"documento" if key == "documento" else "operación"}.', 'original': ''})
        trabajador = selected.get('trabajador')
        if trabajador == 'nuevo':
            try:
                Trabajador(apellidos_nombres=v['nombre'], dni=v['dni']).full_clean()
            except ValidationError:
                mensaje = 'El nombre o DNI es demasiado largo o no es válido.'
                issues.append({'campo': 'trabajador', 'mensaje': mensaje, 'severidad': 'ERROR', 'original': ''})
                problemas.append({'tipo': 'archivo', 'texto': mensaje, 'original': ''})
        op = selected.get('operacion')
        fecha = date.fromisoformat(v['fecha_movimiento']) if v['fecha_movimiento'] else None
        if fecha and not choices.get('inicio') and not hoy - timedelta(days=5 * 366) <= fecha <= hoy + timedelta(days=400):
            issues.append({'campo': 'movimiento', 'mensaje': 'La fecha parece equivocada; confírmela.', 'severidad': 'ERROR', 'original': v['fecha_movimiento']})
        falta_fecha = not fecha
        for campo, tipo in (('movimiento', 'inicio'), ('final', 'final')):
            for i in issues:
                if i['campo'] == campo and (i['severidad'] == 'ERROR' or (campo == 'movimiento' and not fecha)):
                    problemas.append({'tipo': tipo, 'texto': i['mensaje'], 'original': i['original']})
                    break
        sin_regla = False
        if op:
            if op.requiere_fecha_final is None:
                sin_regla = True
                issues.append({'campo': 'operacion', 'mensaje': 'La operación no tiene definido si lleva fecha final.', 'severidad': 'ALERTA', 'original': ''})
            elif op.requiere_fecha_final and not v['fecha_final'] and not any(p['tipo'] == 'final' for p in problemas):
                falta_fecha = True
                mensaje = f'{op.nombre} necesita fecha final.'
                issues.append({'campo': 'final', 'mensaje': mensaje, 'severidad': 'ALERTA', 'original': ''})
                problemas.append({'tipo': 'final', 'texto': mensaje, 'original': ''})
        incompleto = falta_fecha or sin_regla
        periodo = periodo_para(fecha, refs.periodos) if fecha else lote.periodo
        if v.get('item') and len(v['item']) > 40:
            mensaje = 'El ítem supera 40 caracteres.'
            issues.append({'campo': 'item', 'mensaje': mensaje, 'severidad': 'ERROR', 'original': v['item'][:100]})
            problemas.append({'tipo': 'archivo', 'texto': mensaje, 'original': v['item'][:100]})
        iguales, parecidos = [], []
        if trabajador and trabajador != 'nuevo' and op and 'documento' in selected:
            iguales, parecidos = comparar_existentes(refs, trabajador, selected['documento'], op, v)
        identidad = {k: v[k] for k in v if k not in ('issues', 'item')}
        identidad['nombre'] = normalizar(v['nombre'])
        for key in ('documento', 'operacion'):
            identidad[key] = {'nombre': normalizar(v[key]['nombre']), 'codigo': v[key]['codigo']}
        identidad['elegidos'] = {k: 'nuevo' if obj == 'nuevo' else str(obj.pk) for k, obj in selected.items()}
        huella = firma(identidad)
        repetida = huella in fingerprints
        fingerprints.add(huella)
        posible = bool(iguales or parecidos or repetida)
        if posible:
            total['duplicadas'] += 1
            mensaje = ('Ya estaba registrada.' if iguales else 'Está repetida en el mismo archivo.' if repetida
                       else 'Ya hay un registro parecido de esta persona en esa fecha.')
            issues.append({'campo': 'duplicado', 'mensaje': mensaje, 'severidad': 'ALERTA', 'original': ''})
            if not iguales and not repetida:
                problemas.append({'tipo': 'parecido', 'texto': mensaje, 'original': ''})
        accion = choices.get('accion') or ('omitir' if posible else 'importar')
        error = any(i['severidad'] == 'ERROR' for i in issues)
        importar = accion != 'omitir' and not error and (not falta_fecha or permitir_incompletos)
        if posible and accion != 'confirmar_duplicado': importar = False
        if importar:
            estado = 'lista'
        elif choices.get('accion') == 'omitir':
            estado = 'omitida'
            issues.append({'campo': 'decision', 'mensaje': 'No se guardó por decisión de quien revisó.', 'severidad': 'ALERTA', 'original': ''})
        else:
            estado = 'registrada' if iguales or repetida else 'revisar'
        if error: total['errores'] += 1
        if incompleto: total['incompletas'] += 1
        total['listas' if importar else 'omitidas'] += 1
        if estado in ('registrada', 'revisar'): total['registradas' if estado == 'registrada' else 'revisar'] += 1
        visual = {k: date.fromisoformat(v[k]).strftime('%d/%m/%Y') if v[k] else None for k in ('fecha_movimiento', 'fecha_final')}
        visual.update({k: time.fromisoformat(v[k]).strftime('%H:%M') if v[k] else None for k in ('hora_salida', 'hora_retorno')})
        for key, _ in CAMPOS_FICHA:
            obj = selected.get(key)
            nombre = v['nombre'] if key == 'trabajador' else v[key]['nombre']
            visual[key] = nombre.strip() if obj in (None, 'nuevo') else obj.apellidos_nombres if key == 'trabajador' else obj.nombre
        filas.append({'fila': rownum, 'valores': v, 'visual': visual, 'estado': estado, 'problemas': problemas,
            'elegidos': {k: 'nuevo' if obj == 'nuevo' else str(obj.pk) for k, obj in selected.items()},
            'versiones': {k: obj.updated_at.isoformat() for k, obj in selected.items() if obj != 'nuevo'},
            'issues': issues, 'importar': importar, 'incompleto': incompleto, 'duplicados': iguales or parecidos,
            'posible_duplicado': posible, 'accion': accion, 'decision': choices, 'huella': huella, 'periodo_id': periodo.pk})
    signature = firma({'filas': filas, 'totales': total})
    nuevos = sorted({f['visual']['trabajador'] for f in filas if f['importar'] and f['elegidos'].get('trabajador') == 'nuevo'})
    return {'filas': filas, 'totales': total, 'firma': signature, 'grupos': list(grupos.values()), 'nuevos': nuevos}


@transaction.atomic
def revisar(lote_id, resoluciones, permitir_incompletos):
    lote = LoteImportacion.objects.select_for_update().select_related('periodo').get(pk=lote_id)
    plan = preparar_plan(lote, resoluciones, permitir_incompletos)
    lote.datos_temporales.update(resoluciones=resoluciones, permitir_incompletos=permitir_incompletos,
        firma=plan['firma'], revision=uuid.uuid4().hex)
    lote.save(update_fields=['datos_temporales'])
    return lote, plan


@transaction.atomic
def aplicar_decisiones(lote_id, revision, resoluciones):
    """Aplica lo que se eligió en pantalla, siempre sobre la versión que se mostró."""
    lote = LoteImportacion.objects.select_for_update().select_related('periodo').get(pk=lote_id)
    if lote.datos_temporales.get('revision') != revision:
        raise ErrorImportacion('Esta revisión cambió en otra ventana. Verifique los datos y guarde otra vez.')
    plan = preparar_plan(lote)
    if plan['firma'] != lote.datos_temporales.get('firma'):
        raise ErrorImportacion('Los datos del sistema cambiaron mientras revisaba. Verifique y guarde otra vez.')
    if resoluciones == lote.datos_temporales.get('resoluciones'):
        return lote, plan
    return revisar(lote_id, resoluciones, False)


@transaction.atomic
def confirmar(lote_id, user, revision):
    lote = LoteImportacion.objects.select_for_update().select_related('periodo').get(pk=lote_id)
    if lote.estado in ESTADOS_FINALES:
        return lote  # Confirmación repetida idempotente; nunca vuelve a insertar.
    if lote.datos_temporales.get('revision') != revision:
        raise ErrorImportacion('Esta revisión cambió en otra ventana. Verifique los datos y guarde otra vez.')
    plan = preparar_plan(lote, permitir_incompletos=lote.datos_temporales.get('permitir_incompletos', False))
    if lote.datos_temporales.get('firma') != plan['firma']:
        raise ErrorImportacion('Los datos del sistema cambiaron mientras revisaba. Verifique y guarde otra vez.')
    if not plan['totales']['listas']:
        raise ErrorImportacion('No hay registros nuevos para guardar.')
    nuevos, incidencias = {}, []
    for row in plan['filas']:
        v = row['valores']
        incidencias += [IncidenciaImportacion(lote=lote, fila=row['fila'], campo=issue['campo'], mensaje=issue['mensaje'],
            severidad=issue['severidad'], valor_original=issue.get('original') or '') for issue in row['issues']]
        if not row['importar']:
            continue
        ids = row['elegidos']; tid = ids['trabajador']
        if tid == 'nuevo':
            if not user.has_perm('control.add_trabajador'):
                raise ErrorImportacion('Su cuenta no tiene permiso para crear trabajadores. Asigne una ficha existente.')
            key = (normalizar(v['nombre']), v['dni'])
            if key not in nuevos:
                worker = Trabajador(apellidos_nombres=v['nombre'], dni=v['dni'])
                worker.full_clean(); worker.save(); registrar(worker, user, 'crear_por_importacion')
                nuevos[key] = worker.pk
            tid = nuevos[key]
        datos = {k: v[k] for k in ('cud', 'observaciones')}
        datos['observaciones'] = datos['observaciones'] or ''
        for k in ('fecha_movimiento', 'fecha_final'):
            datos[k] = date.fromisoformat(v[k]) if v[k] else None
        for k in ('hora_salida', 'hora_retorno'):
            datos[k] = time.fromisoformat(v[k]) if v[k] else None
        obj = Justificacion(periodo_id=row['periodo_id'], trabajador_id=tid, tipo_documento_id=ids['documento'],
            tipo_operacion_id=ids['operacion'], fuente='EXCEL', created_by=user, updated_by=user,
            lote_importacion=lote, fila_origen=row['fila'], item_origen=v['item'] or '', huella=row['huella'],
            estado_calidad='INCOMPLETO_LEGADO' if row['incompleto'] else 'COMPLETO', **datos)
        obj.full_clean(); obj.save()
        registrar(obj, user, 'importar', contexto={'fila': row['fila'], 'lote': lote.pk})
    IncidenciaImportacion.objects.bulk_create(incidencias)
    lote.insertados = plan['totales']['listas']; lote.omitidos = lote.total_leidos - lote.insertados
    lote.alertas = sum(len(row['issues']) for row in plan['filas'])
    lote.estado = 'CONFIRMADO'; lote.datos_temporales = {}; lote.save()
    registrar(lote, user, 'confirmar_importacion')
    return lote


@transaction.atomic
def anular_lote(lote_id, user, motivo):
    lote = LoteImportacion.objects.select_for_update().get(pk=lote_id)
    if lote.estado != 'CONFIRMADO' or not motivo.strip():
        raise ErrorImportacion('El lote no está confirmado o falta motivo.')
    cierre = HistorialCambio.objects.filter(entidad='loteimportacion', objeto_id=lote.pk, accion='confirmar_importacion').first()
    rows = list(Justificacion.objects.select_for_update().filter(lote_importacion=lote))
    if not cierre or any(obj.updated_at > cierre.fecha for obj in rows):
        raise ErrorImportacion('El lote tiene modificaciones posteriores. Revise y anule registros individualmente.')
    for obj in rows:
        obj.anulada = True; obj.motivo_anulacion = motivo; obj.anulada_at = timezone.now()
        obj.anulada_by = obj.updated_by = user; obj.save()
        registrar(obj, user, 'anular_lote', contexto={'motivo': motivo, 'lote': lote.pk})
    lote.estado = 'ANULADO'; lote.save(update_fields=['estado'])
    registrar(lote, user, 'anular_lote', contexto={'motivo': motivo})
    return lote
