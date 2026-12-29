from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .audit import registrar
from .excel_forms import SeleccionarHojaForm, SubirExcelForm
from .importacion import (ErrorImportacion, anular_lote, aplicar_decisiones, clave_origen, confirmar,
    crear_borrador, preparar_plan, revisar, seleccionar_hoja, vigente)
from .models import LoteImportacion
from .xlsx_parser import CAMPOS, ErrorXLSX, leer_archivo


def propio(request, pk):
    lote = get_object_or_404(LoteImportacion.objects.select_related('periodo', 'usuario'), pk=pk)
    if lote.usuario_id != request.user.pk and not request.user.has_perm('control.change_loteimportacion'):
        raise PermissionDenied
    if lote.estado in ('SELECCION', 'PREVIA') and not vigente(lote):
        lote.datos_temporales = {}; lote.estado = 'EXPIRADO'; lote.save()
    return lote


def base_context(lote=None):
    return {'tipo': 'importar', 'titulo': 'Importar Excel', 'lote': lote}


def abrir_hoja(request, lote, hoja):
    """Prepara la revisión de una hoja; si ya se subió, lleva a su resumen."""
    target = seleccionar_hoja(lote.pk, hoja)
    if target.usuario_id != request.user.pk and not request.user.has_perm('control.change_loteimportacion'):
        raise ErrorImportacion('Este archivo ya lo subió otra persona. No se volvió a guardar.')
    if target.estado == 'PREVIA':
        return redirect('importacion_revisar', pk=target.pk)
    messages.info(request, f'Este archivo ya se subió el {timezone.localtime(target.fecha):%d/%m/%Y}. No se volvió a guardar.')
    return redirect('importacion_resumen', pk=target.pk)


@never_cache
@login_required
@permission_required(['control.importar_excel', 'control.add_justificacion', 'control.view_justificacion'], raise_exception=True)
@require_http_methods(['GET', 'POST'])
def importar_excel(request):
    form = SubirExcelForm(request.POST if request.method == 'POST' else None, request.FILES or None)
    no_reconocido = False
    if request.method == 'POST' and form.is_valid():
        try:
            d = form.cleaned_data
            parsed = leer_archivo(d['archivo'], d['encabezado'], d['primera_fila'],
                                  {k: d['col_' + k] for k in CAMPOS})
            lote = crear_borrador(parsed, d['archivo'].name, None, request.user)
            hojas = [nombre for nombre, hoja in parsed['hojas'].items() if hoja['filas']]
            if len(hojas) == 1:
                return abrir_hoja(request, lote, hojas[0])
            return redirect('importacion_revisar', pk=lote.pk)
        except (ErrorXLSX, ErrorImportacion) as exc:
            no_reconocido = isinstance(exc, ErrorXLSX)
            form.add_error('archivo', str(exc))
    ctx = base_context()
    ctx.update(form=form, avanzadas=[f for f in form if f.name != 'archivo'],
               mostrar_avanzadas=no_reconocido or any(f.errors for f in form if f.name != 'archivo'))
    return render(request, 'control/excel/subir.html', ctx)


def decisiones(request, lote):
    result = {}
    for row in lote.datos_temporales.get('filas', []):
        num, elegido = str(row['fila']), {}
        for campo in ('trabajador', 'documento', 'operacion'):
            valor = request.POST.get(f'{campo}_{clave_origen(row, campo)}', '')
            if valor == 'nuevo' or valor.isdigit():
                elegido[campo] = valor[:20]
        for campo in ('inicio', 'final'):
            if request.POST.get(f'{campo}_{num}'):
                elegido[campo] = request.POST[f'{campo}_{num}'][:10]
        if request.POST.get(f'accion_{num}') in ('omitir', 'confirmar_duplicado'):
            elegido['accion'] = request.POST[f'accion_{num}']
        if f'visible_{num}' in request.POST and f'incluir_{num}' not in request.POST:
            elegido['accion'] = 'omitir'
        if elegido:
            result[num] = elegido
    return result


@never_cache
@login_required
@permission_required(['control.importar_excel', 'control.add_justificacion', 'control.view_justificacion'], raise_exception=True)
@require_http_methods(['GET', 'POST'])
def importacion_revisar(request, pk):
    lote = propio(request, pk)
    if lote.estado not in ('SELECCION', 'PREVIA'):
        return redirect('importacion_resumen', pk=lote.pk)
    accion = request.POST.get('accion') if request.method == 'POST' else None
    if accion == 'cancelar':
        with transaction.atomic():
            locked = LoteImportacion.objects.select_for_update().get(pk=lote.pk)
            if locked.estado in ('SELECCION', 'PREVIA'):
                locked.estado = 'CANCELADO'; locked.datos_temporales = {}; locked.save()
                registrar(locked, request.user, 'cancelar_previsualizacion')
        messages.info(request, 'Se canceló la carga. No se guardó ningún registro.')
        return redirect('importar_excel')
    ctx = base_context(lote)
    if lote.estado == 'SELECCION':
        form = SeleccionarHojaForm(request.POST if request.method == 'POST' else None,
                                  hojas=lote.datos_temporales['hojas'])
        if request.method == 'POST' and form.is_valid():
            try:
                return abrir_hoja(request, lote, form.cleaned_data['hoja'])
            except ErrorImportacion as exc:
                form.add_error(None, str(exc))
        ctx.update(form=form)
        return render(request, 'control/excel/hoja.html', ctx)
    error = plan = None
    try:
        if accion in ('guardar', 'guardar_listos', 'actualizar'):
            lote, plan = aplicar_decisiones(lote.pk, request.POST.get('revision', ''), decisiones(request, lote))
            if accion != 'actualizar' and (accion == 'guardar_listos' or not plan['totales']['revisar']):
                lote = confirmar(lote.pk, request.user, lote.datos_temporales['revision'])
                return redirect('importacion_resumen', pk=lote.pk)
            if accion == 'guardar':
                error = f'Falta decidir {plan["totales"]["revisar"]} de las filas. Todavía no se guardó nada.'
    except (ErrorImportacion, ValidationError) as exc:
        error = str(exc) if isinstance(exc, ErrorImportacion) else 'Una fila tiene un dato que no se puede guardar. Corrija el Excel y vuelva a subirlo; no se guardó nada.'
        lote.refresh_from_db()
        if lote.estado != 'PREVIA' or not vigente(lote):
            return redirect('importacion_resumen', pk=lote.pk)
        plan = None
    if plan is None:
        plan = preparar_plan(lote)
        if plan['firma'] != lote.datos_temporales.get('firma'):
            # Se guarda la versión que se muestra para detectar cambios al confirmar.
            lote, plan = revisar(lote.pk, lote.datos_temporales.get('resoluciones', {}), False)
    filas = plan['filas']
    for f in filas:
        # Lo ya resuelto viaja oculto mientras la fila espera otra decisión.
        visibles = {p['tipo'] for p in f['problemas']}
        f['ocultos'] = [(k, f['decision'][k]) for k in ('inicio', 'final') if f['decision'].get(k) and k not in visibles]
        if f['decision'].get('accion') == 'confirmar_duplicado' and 'parecido' not in visibles:
            f['ocultos'].append(('accion', 'confirmar_duplicado'))
        f['parecido'] = 'parecido' in visibles
    ctx.update(plan=plan, error=error, revision=lote.datos_temporales['revision'],
        listas=[f for f in filas if f['estado'] in ('lista', 'omitida')],
        registradas=[f for f in filas if f['estado'] == 'registrada'],
        # Las que solo esperan una ficha se resuelven en su grupo, no se repiten.
        pendientes=[f for f in filas if f['estado'] == 'revisar' and f['problemas']],
        sin_final=sum(f['estado'] == 'revisar' and bool(f['valores']['fecha_movimiento']) and any(p['tipo'] == 'final' for p in f['problemas']) for f in filas),
        octubre='cud_omitido_por_desalineacion_octubre' in lote.reglas_aplicadas)
    return render(request, 'control/excel/previa.html', ctx)


@never_cache
@login_required
@permission_required(['control.importar_excel', 'control.add_justificacion', 'control.view_justificacion'], raise_exception=True)
@require_http_methods(['GET', 'POST'])
def importacion_resumen(request, pk):
    lote = propio(request, pk)
    if lote.estado in ('SELECCION', 'PREVIA'):
        return redirect('importacion_revisar', pk=lote.pk)
    error = None
    if request.method == 'POST':
        if not request.user.has_perm('control.anular_justificacion'):
            raise PermissionDenied
        try:
            lote = anular_lote(lote.pk, request.user, request.POST.get('motivo', '')[:2000])
        except ErrorImportacion as exc:
            error = str(exc)
    ctx = base_context(lote)
    registros = lote.justificacion_set.select_related('trabajador', 'tipo_operacion').order_by('fila_origen')
    guardadas = lote.justificacion_set.values('fila_origen')
    ctx.update(error=error, registros=Paginator(registros, 25).get_page(request.GET.get('page')),
        fuera=Paginator(lote.incidencias.exclude(fila__in=guardadas).order_by('fila', 'pk'), 50).get_page(request.GET.get('fuera_page')),
        avisos=Paginator(lote.incidencias.filter(fila__in=guardadas).order_by('fila', 'pk'), 50).get_page(request.GET.get('aviso_page')))
    return render(request, 'control/excel/resumen.html', ctx)
