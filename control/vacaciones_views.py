import re
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from .models import CuentaVacacion, MovimientoVacacion, EvidenciaVacacion
from .audit import registrar, snapshot
from .memorandum import descargar_memorandum
from .vacaciones import anios_con_asignacion, pendientes_por_anio, resumen
from .vacaciones_forms import AltaMovimientoForm, CuentaForm, MovimientoForm
from .vacaciones_vinculadas import editar_vinculado, eliminar_vinculado, enlace_de


@never_cache
@login_required
@permission_required('control.view_cuentavacacion',raise_exception=True)
@require_safe
def lista(request):
    qs=CuentaVacacion.objects.filter(eliminada=False).prefetch_related('movimientos')
    q=request.GET.get('q','').strip()[:250]
    from .regimenes import filtrar_regimen,opciones_regimen
    regime=request.GET.get('regimen_laboral','')[:80]
    qs=filtrar_regimen(qs,regime)
    if q: qs=qs.filter(Q(nombre__icontains=q)|Q(dni__contains=q))
    page=Paginator(qs,25).get_page(request.GET.get('page'))
    rows=[resumen(c) for c in page]
    anios=anios_con_asignacion()
    for r in rows: r['pendientes']=pendientes_por_anio(r,anios)
    return render(request,'control/vacaciones/lista.html',dict(titulo='Control de vacaciones',tipo='control_vacaciones',
        pagina=page,filas=rows,anios_pendientes=anios,q=q,regimen_laboral=regime,
        # Los practicantes no tienen vacaciones; siguen en los filtros de Consultas y Trabajadores.
        regimenes=[o for o in opciones_regimen() if o[0]!='PRACTICANTE']))


@never_cache
@login_required
@permission_required('control.view_cuentavacacion',raise_exception=True)
@require_safe
def ficha(request,pk):
    c=get_object_or_404(CuentaVacacion,pk=pk,eliminada=False)
    r=resumen(c)
    r['pendientes']=pendientes_por_anio(r,anios_con_asignacion())
    movimientos = [fila for fila in r['filas'] if fila['codigo'] != '09']
    etiquetas={'05':'Vacaciones','32':'Media jornada'}
    anios=sorted({fila['periodo'] or '__sin__' for fila in movimientos},reverse=True)
    tipos=sorted({fila['codigo'] for fila in movimientos})
    seleccionados=request.GET.getlist('anio')
    tipo_movimiento=request.GET.get('tipo_movimiento','')
    visibles=[fila for fila in movimientos
              if (not seleccionados or (fila['periodo'] or '__sin__') in seleccionados)
              and (not tipo_movimiento or fila['codigo']==tipo_movimiento)]
    # La ordenación estable conserva los empates del historial y deja al final las filas sin fecha.
    visibles.sort(key=lambda fila: -(fila['fecha'] or fila['inicio']).toordinal()
                  if fila['fecha'] or fila['inicio'] else 0)
    from decimal import Decimal
    descontado=sum((fila['dias'] or Decimal(0) for fila in visibles
                    if fila['estado']=='VIGENTE'),Decimal(0))
    evidencias_ids = set(EvidenciaVacacion.objects.filter(movimiento_id__in=[fila['pk'] for fila in visibles])
                         .values_list('movimiento_id', flat=True))
    return render(request,'control/vacaciones/ficha.html',dict(titulo=c.nombre,tipo='control_vacaciones',r=r,
        filas_visibles=visibles,evidencias_ids=evidencias_ids,total_movimientos=len(movimientos),total_visible=descontado,filtrado=bool(seleccionados or tipo_movimiento),
        anios_movimientos=[(a,'Sin periodo' if a=='__sin__' else a) for a in anios],
        anios_seleccionados=seleccionados,tipo_movimiento=tipo_movimiento,
        tipos_movimientos=[(codigo,etiquetas.get(codigo,f'Código {codigo}')) for codigo in tipos]))


@never_cache
@login_required
@permission_required(['control.view_cuentavacacion','control.exportar_resultados'],raise_exception=True)
@require_safe
def formatos(request,pk):
    from django import forms
    from django.utils import timezone
    from .vacaciones_word import generar_docx, generar_integrado, anios_disponibles
    c=get_object_or_404(CuentaVacacion.objects.prefetch_related('movimientos'),pk=pk,eliminada=False)
    class Opciones(forms.Form):
        anio=forms.IntegerField(label='Año de las fechas Del/Al (solo formatos anuales)',required=False,min_value=1900,max_value=9999,initial=timezone.localdate().year)
        formato=forms.ChoiceField(label='Formato',choices=[('informe','Informe anual'),('record','Récord anual'),('integrado','Todos los años')])
        tipo_archivo=forms.ChoiceField(label='Formato de archivo',choices=[('word','Word'),('pdf','PDF')],required=False,initial='word')
        def clean(self):
            data=super().clean()
            if data.get('formato')!='integrado' and not data.get('anio'):
                self.add_error('anio','Indique el año para el formato anual.')
            return data
    form=Opciones(request.GET if request.GET.get('generar') else None)
    years=anios_disponibles(c)
    if form.is_bound and form.is_valid():
        year=form.cleaned_data['anio']; choice=form.cleaned_data['formato']
        name=re.sub(r'[^\w .-]','',c.nombre).strip() or c.dni
        from .vacaciones_pdf import convertir_docx
        pdf=form.cleaned_data.get('tipo_archivo')=='pdf'
        extension='pdf' if pdf else 'docx'
        def contenido(data): return convertir_docx(data) if pdf else data
        try:
            if choice=='integrado':
                data=contenido(generar_integrado(c)); filename=f'Record_informe_{name}_todos_los_anios.{extension}'
                mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            else:
                data=contenido(generar_docx(c,year,choice)); filename=f'{choice}_{name}_{year}.{extension}'
                mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            if pdf: mime='application/pdf'
            response=HttpResponse(data,content_type=mime)
            response['Content-Disposition']=content_disposition_header(True,filename)
            return response
        except ValueError as exc: form.add_error(None,str(exc))
    return render(request,'control/vacaciones/formatos.html',dict(titulo='Generar formato',tipo='control_vacaciones',cuenta=c,form=form,anios=years))


@never_cache
@login_required
@permission_required('control.change_cuentavacacion',raise_exception=True)
@require_http_methods(['GET','POST'])
def editar(request,pk=None,movimiento=None,nuevo=False):
    if movimiento and (enlace:=enlace_de(pk,movimiento)): return editar_vinculado(request,pk,enlace)
    imprimir = nuevo and request.POST.get('imprimir_memorandum') == '1'
    with transaction.atomic():
        if pk is None and not request.user.has_perm('control.add_cuentavacacion'):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        target_id=request.POST.get('cuenta','') if request.method=='POST' else ''
        ids=[pk] if pk else []
        if target_id.isdigit(): ids.append(int(target_id))
        locked=list(CuentaVacacion.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
        c=get_object_or_404(CuentaVacacion,pk=pk,eliminada=False) if pk else CuentaVacacion()
        obj=(MovimientoVacacion(cuenta=c) if nuevo else get_object_or_404(MovimientoVacacion,pk=movimiento,cuenta=c)) if (movimiento or nuevo) else c
        before=snapshot(obj) if obj.pk else None
        Form = AltaMovimientoForm if nuevo else MovimientoForm if movimiento else CuentaForm
        form=Form(request.POST or None,instance=obj)
        if request.method=='POST' and form.is_valid():
            if obj.pk and form.cleaned_data['version'] != obj.updated_at.isoformat():
                form.add_error(None,'La ficha cambió mientras editaba. Recargue antes de guardar.')
            else:
                changed=form.save(commit=False)
                if nuevo and (token := form.cleaned_data['token_alta']):
                    # Las solicitudes de la misma alta se serializan mediante el bloqueo de la cuenta.
                    clave = f'alta:{request.user.pk}:{changed.cuenta_id}:{token.hex}'
                    existente = MovimientoVacacion.objects.filter(cuenta=changed.cuenta, origen_clave=clave).first()
                    if existente:
                        if imprimir:
                            return descargar_memorandum(existente)
                        return redirect('vacacion_ficha', pk=existente.cuenta_id)
                    changed.origen_clave = clave
                if isinstance(changed,CuentaVacacion):
                    changed.asignaciones={str(y):str(form.cleaned_data[f'anio_{y}']) if form.cleaned_data.get(f'anio_{y}') is not None else None for y in range(2022,2031)}
                changed.save()
                c.refresh_from_db()
                registrar(changed,request.user,'editar' if before else 'crear',before,
                          {'motivo':form.cleaned_data.get('motivo','')})
                if isinstance(changed,CuentaVacacion):
                    from .regimenes import propagar_regimen
                    propagar_regimen(changed,request.user,before)
                messages.success(request,'Cambio guardado y auditado.')
                affected=changed.cuenta if isinstance(changed,MovimientoVacacion) else c
                saldo=resumen(affected)['pendiente']
                if saldo<0:
                    messages.warning(request,f'Saldo negativo: {saldo} días. El consumo excede las asignaciones registradas en {-saldo} días.')
                if imprimir:
                    return descargar_memorandum(changed)
                return redirect('vacacion_ficha',pk=affected.pk)
    template = 'control/vacaciones/movimiento_nuevo.html' if nuevo else 'control/formulario.html'
    encabezado = 'Agregar movimiento' if nuevo else 'Editar control de vacaciones'
    return render(request, template, dict(form=form, encabezado=encabezado,
        titulo='Control de vacaciones', tipo='control_vacaciones',
        url_cancelar=reverse('vacacion_ficha', args=[pk]) if pk else reverse('vacacion_lista')))


@never_cache
@login_required
@permission_required('control.view_cuentavacacion',raise_exception=True)
@permission_required('control.exportar_resultados',raise_exception=True)
@require_safe
def exportar(request,pk=None):
    from .vacaciones_xlsx import exportar_control
    qs=CuentaVacacion.objects.filter(eliminada=False).prefetch_related('movimientos')
    qs=qs.filter(habilitada=True)
    qs=qs.filter(pk=pk) if pk else qs
    q=request.GET.get('q','').strip()[:250]
    if q and not pk: qs=qs.filter(Q(nombre__icontains=q)|Q(dni__contains=q))
    if not pk:
        from .regimenes import filtrar_regimen
        qs=filtrar_regimen(qs,request.GET.get('regimen_laboral','')[:80])
    if pk: get_object_or_404(qs)
    results=[resumen(c) for c in qs]
    if request.GET.get('agrupar_regimen')=='1' and not pk:
        from .exportacion_regimen import exportar_vacaciones_agrupadas
        data=exportar_vacaciones_agrupadas(results)
    else:data=exportar_control(results)
    response=HttpResponse(data,content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    filename='control-vacaciones.xlsx'
    if len(results)==1:
        nombre=re.sub(r'[<>:"/\\|?*\x00-\x1f]',' ',results[0]['cuenta'].nombre)
        nombre=' '.join(nombre.split()).strip(' .')[:150].rstrip(' .')
        filename=(nombre or results[0]['cuenta'].dni)+'.xlsx'
    response['Content-Disposition']=content_disposition_header(True,filename)
    response['Cache-Control']='private, no-store'
    return response


@never_cache
@login_required
@permission_required('control.change_cuentavacacion',raise_exception=True)
@require_http_methods(['GET','POST'])
def eliminar(request,pk,movimiento=None):
    if movimiento and (enlace:=enlace_de(pk,movimiento)): return eliminar_vinculado(request,pk,enlace)
    with transaction.atomic():
        cuenta=get_object_or_404(CuentaVacacion.objects.select_for_update(),pk=pk,eliminada=False)
        obj=get_object_or_404(MovimientoVacacion,pk=movimiento,cuenta=cuenta) if movimiento else cuenta
        error=None
        if request.method=='POST':
            if request.POST.get('version')!=obj.updated_at.isoformat():
                error='Los datos cambiaron. Recargue antes de eliminar.'
            elif request.POST.get('accion')=='permanente':
                if not movimiento or not request.user.has_perm('control.delete_movimientovacacion'):
                    from django.core.exceptions import PermissionDenied
                    raise PermissionDenied
                if request.POST.get('confirmar')!='ELIMINAR' or not request.POST.get('motivo','').strip():
                    error='Escriba ELIMINAR y un motivo para confirmar la eliminación permanente.'
                else:
                    before=snapshot(obj)
                    registrar(obj,request.user,'eliminar_permanentemente',before,
                              {'registro_eliminado':before,'motivo':request.POST['motivo'].strip()[:2000]})
                    obj.delete()
                    messages.success(request,'Movimiento eliminado permanentemente. La auditoría se conserva.')
                    return redirect('vacacion_ficha',pk=pk)
            else:
                before=snapshot(obj)
                if movimiento:
                    obj.estado='ANULADO'
                    obj.motivo='Eliminado desde el control de vacaciones'
                else:
                    obj.eliminada=True
                obj.save()
                registrar(obj,request.user,'eliminar_logicamente',before)
                messages.success(request,'Registro eliminado.')
                return redirect('vacacion_ficha',pk=pk) if movimiento else redirect('vacacion_lista')
    return render(request,'control/vacaciones/eliminar.html',dict(titulo='Eliminar registro',tipo='control_vacaciones',
        objeto=obj,cuenta=cuenta,movimiento=movimiento,error=error,version=obj.updated_at.isoformat()))


@never_cache
@login_required
@permission_required('control.change_cuentavacacion',raise_exception=True)
@require_http_methods(['POST'])
def habilitacion(request,pk):
    with transaction.atomic():
        cuenta=get_object_or_404(CuentaVacacion.objects.select_for_update(),pk=pk,eliminada=False)
        if request.POST.get('version')!=cuenta.updated_at.isoformat():
            return HttpResponse('La ficha cambió. Recargue antes de cambiar su habilitación.',status=409)
        value=request.POST.get('habilitada')
        if value not in ('0','1'):return HttpResponse('Habilitación inválida.',status=400)
        enabled=value=='1'
        if cuenta.habilitada!=enabled:
            before=snapshot(cuenta);cuenta.habilitada=enabled;cuenta.save(update_fields=['habilitada','updated_at'])
            registrar(cuenta,request.user,'habilitar' if enabled else 'inhabilitar',before)
        url=reverse('vacacion_lista')
        from urllib.parse import urlencode
        filters={key:request.POST.get(key,'') for key in ('q','regimen_laboral','page')}
        return redirect(url+'?'+urlencode(filters))
