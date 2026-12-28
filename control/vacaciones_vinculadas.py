"""Edición y anulación, desde el control, de movimientos que nacen en Consultas.

La justificación sigue siendo la fuente: aquí se guarda en ella y la
sincronización actualiza el consumo, para que ambos registros no difieran.
"""
from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from .audit import registrar, snapshot
from .justificacion_forms import contiene, periodo_para
from .models import CuentaVacacion, EnlaceVacacion, Justificacion, MovimientoVacacion, TipoOperacion
from .vacaciones import resumen
from .vacaciones_sync import cantidad

ESTADOS = [('VIGENTE', 'Vigente'), ('ANULADO', 'Anulado')]


def enlace_de(pk, movimiento):
    return (EnlaceVacacion.objects.select_related('justificacion__tipo_operacion')
            .filter(movimiento_id=movimiento, movimiento__cuenta_id=pk, movimiento__cuenta__eliminada=False).first())


class MovimientoVinculadoForm(forms.Form):
    version = forms.CharField(widget=forms.HiddenInput)
    periodo = forms.CharField(label='Periodo', required=False,
        max_length=MovimientoVacacion._meta.get_field('periodo').max_length)
    tipo_operacion = forms.ModelChoiceField(label='Tipo', queryset=TipoOperacion.objects.none(), empty_label=None)
    inicio = forms.DateField(label='Del', input_formats=['%Y-%m-%d', '%d/%m/%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    fin = forms.DateField(label='Al', required=False, input_formats=['%Y-%m-%d', '%d/%m/%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        help_text='Los días se calculan con estas fechas. Media jornada descuenta 0,5 en una sola fecha.')
    cud = forms.CharField(label='CUD', required=False, strip=False, max_length=100)
    observaciones = forms.CharField(label='Observaciones', required=False, widget=forms.Textarea(attrs={'rows': 3}))
    estado = forms.ChoiceField(label='Estado', choices=ESTADOS, help_text='Un registro anulado no descuenta días.')
    motivo = forms.CharField(label='Motivo del cambio', max_length=2000, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, justificacion, movimiento, puede_anular, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.update(version=version_de(justificacion, movimiento), periodo=movimiento.periodo,
            tipo_operacion=justificacion.tipo_operacion_id, inicio=justificacion.fecha_movimiento,
            fin=justificacion.fecha_final, cud=movimiento.cud or justificacion.cud or '',
            observaciones=justificacion.observaciones,
            estado='ANULADO' if justificacion.anulada else 'VIGENTE')
        tipo = self.fields['tipo_operacion']
        tipo.queryset = TipoOperacion.objects.filter(grupo_especial='VACACIONES').filter(
            Q(activo=True) | Q(pk=justificacion.tipo_operacion_id)).order_by('codigo_externo')
        tipo.label_from_instance = lambda obj: obj.nombre
        self.fields['estado'].disabled = not puede_anular

    def clean(self):
        data = super().clean()
        inicio, fin, tipo = data.get('inicio'), data.get('fin'), data.get('tipo_operacion')
        if inicio and tipo and 'fin' not in self.errors:
            if fin and fin < inicio:
                self.add_error('fin', 'La fecha final es anterior al inicio.')
            elif tipo.codigo_externo == '32':
                if fin and fin != inicio:
                    self.add_error('fin', 'La media jornada corresponde a una sola fecha.')
                data['fin'] = inicio
            elif not fin:
                self.add_error('fin', 'Ingrese la fecha final.')
        return data


def version_de(justificacion, movimiento):
    return f'{justificacion.updated_at.isoformat()}|{movimiento.updated_at.isoformat()}'


def cambiar_estado(j, anular, motivo, user):
    j.anulada = anular
    j.motivo_anulacion = motivo if anular else ''
    j.anulada_at = timezone.now() if anular else None
    j.anulada_by = user if anular else None


def aviso_origen(request, enlace):
    """Sin permiso, o si el registro ya no es de vacaciones, se corrige en Consultas."""
    return render(request, 'control/vacaciones/movimiento_enlazado.html',
                  dict(enlace=enlace, cuenta=enlace.cuenta, tipo='control_vacaciones'))


def bloquear(enlace):
    # Mismo orden que Consultas: primero la justificación y luego el consumo.
    j = Justificacion.objects.select_for_update().get(pk=enlace.justificacion_id)
    return j, MovimientoVacacion.objects.select_for_update().get(pk=enlace.movimiento_id)


def editar_vinculado(request, pk, enlace):
    if (not request.user.has_perm('control.change_justificacion')
            or enlace.justificacion.tipo_operacion.grupo_especial != 'VACACIONES'):
        return aviso_origen(request, enlace)
    with transaction.atomic():
        j, m = bloquear(enlace)
        form = MovimientoVinculadoForm(request.POST if request.method == 'POST' else None, justificacion=j,
            movimiento=m, puede_anular=request.user.has_perm('control.anular_justificacion'))
        if request.method == 'POST' and form.is_valid():
            data = form.cleaned_data
            if data['version'] != version_de(j, m):
                form.add_error(None, 'El registro cambió mientras editaba. Recargue antes de guardar.')
            else:
                destino = guardar(request, j, m, data, 'cud' in form.changed_data)
                return redirect('vacacion_ficha', pk=destino)
    return render(request, 'control/vacaciones/movimiento_vinculado.html', dict(form=form, justificacion=j,
        cuenta=get_object_or_404(CuentaVacacion, pk=pk), encabezado='Editar control de vacaciones',
        titulo='Control de vacaciones', tipo='control_vacaciones', url_cancelar=reverse('vacacion_ficha', args=[pk])))


def guardar(request, j, m, data, cud_cambiado):
    antes, contexto = snapshot(j), {'motivo_edicion': data['motivo']}
    if data['inicio'] != j.fecha_movimiento and not contiene(j.periodo, data['inicio']):
        j.periodo = periodo_para(data['inicio'])
        if not contiene(j.periodo, data['inicio']):
            contexto['asignacion_periodo'] = f'Ningún periodo contiene la fecha; se asignó {j.periodo.titulo}.'
    j.tipo_operacion, j.fecha_movimiento, j.fecha_final = data['tipo_operacion'], data['inicio'], data['fin']
    j.observaciones, j.updated_by = data['observaciones'], request.user
    if cud_cambiado:
        j.cud = data['cud']
    anular, accion = data['estado'] == 'ANULADO', 'editar'
    if anular != j.anulada:
        cambiar_estado(j, anular, data['motivo'], request.user)
        accion = 'anular' if anular else 'reactivar'
    j.save()  # Sincroniza el consumo dentro de esta misma transacción.
    registrar(j, request.user, accion, antes, contexto)

    m.refresh_from_db()
    previo = snapshot(m)
    m.periodo = data['periodo']
    if cud_cambiado:
        m.cud = data['cud']
    if m.estado != 'VIGENTE':
        # La sincronización no copia los datos de un consumo sin descuento.
        dias, _ = cantidad(j)
        m.codigo, m.observaciones = j.tipo_operacion.codigo_externo, j.observaciones
        m.fecha = m.inicio = j.fecha_movimiento
        m.fin, m.dias = j.fecha_final, dias
    if snapshot(m) != previo:
        m.save()
        registrar(m, request.user, 'editar', previo, {'motivo': data['motivo']})

    enlace = EnlaceVacacion.objects.get(justificacion=j)
    if enlace.estado in {'PENDIENTE', 'EXCEPCION'}:
        messages.warning(request, 'El cambio se guardó, pero no descuenta días: ' + enlace.observaciones)
    else:
        messages.success(request, 'Cambio guardado y auditado.')
    saldo = resumen(m.cuenta)['pendiente']
    if saldo < 0:
        messages.warning(request, f'Saldo negativo: {saldo} días. El consumo excede las asignaciones registradas en {-saldo} días.')
    return m.cuenta_id


def eliminar_vinculado(request, pk, enlace):
    if (not request.user.has_perm('control.anular_justificacion')
            or enlace.justificacion.tipo_operacion.grupo_especial != 'VACACIONES'):
        return aviso_origen(request, enlace)
    error = None
    with transaction.atomic():
        j, m = bloquear(enlace)
        if j.anulada:
            messages.info(request, 'Este registro ya está anulado y no descuenta días.')
            return redirect('vacacion_ficha', pk=pk)
        if request.method == 'POST':
            if request.POST.get('version') != version_de(j, m):
                error = 'Los datos cambiaron. Recargue antes de eliminar.'
            elif request.POST.get('accion'):
                error = 'Un registro que viene de Consultas se anula; no se borra permanentemente.'
            else:
                antes = snapshot(j)
                motivo = request.POST.get('motivo', '').strip()[:2000] or 'Anulado desde el control de vacaciones'
                cambiar_estado(j, True, motivo, request.user)
                j.updated_by = request.user
                j.save()
                registrar(j, request.user, 'anular', antes)
                messages.success(request, 'Registro anulado. Los días ya no se descuentan.')
                return redirect('vacacion_ficha', pk=pk)
    return render(request, 'control/vacaciones/eliminar.html', dict(titulo='Eliminar registro', tipo='control_vacaciones',
        objeto=m, cuenta=get_object_or_404(CuentaVacacion, pk=pk), movimiento=m.pk, vinculado=j, error=error,
        version=version_de(j, m)))
