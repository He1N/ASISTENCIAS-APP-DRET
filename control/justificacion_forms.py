from django import forms
from django.db.models import Q
from .autocomplete import BotonesDocumento, configurar_busquedas
from .forms import EstiloForm
from .models import Justificacion, Trabajador, PeriodoAsistencia, TipoDocumento, TipoOperacion
from .webforms import VersionFormulario


def periodo_para(fecha, periodos=None):
    """Periodo que contiene la fecha; si cae en un hueco, el último iniciado antes."""
    if periodos is None:
        periodos = list(PeriodoAsistencia.objects.order_by('-fecha_inicio', '-pk'))
    iniciados = [p for p in periodos if p.fecha_inicio <= fecha]
    return next((p for p in iniciados if contiene(p, fecha)),
                iniciados[0] if iniciados else periodos[-1] if periodos else None)


def contiene(periodo, fecha):
    return periodo.fecha_inicio <= fecha and (not periodo.fecha_fin or fecha <= periodo.fecha_fin)


class JustificacionForm(VersionFormulario, EstiloForm):
    # Se informa en la auditoría cuando ningún periodo contiene la fecha.
    aviso_periodo = ''
    motivo_edicion = forms.CharField(label='Motivo de corrección', required=False,
        max_length=2000, widget=forms.Textarea(attrs={'rows': 2}))

    class Meta:
        model = Justificacion
        fields = ['trabajador', 'tipo_documento', 'tipo_operacion',
                  'fecha_movimiento', 'fecha_final', 'hora_salida', 'hora_retorno',
                  'cud', 'observaciones', 'fecha_recepcion']

    def __init__(self, *args, parametros=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['cud'].strip = False
        self.fields['fecha_movimiento'].required = self.instance.fuente == 'MANUAL'
        self.fields['hora_salida'].input_formats = ['%H:%M', '%H:%M:%S']
        self.fields['hora_retorno'].input_formats = ['%H:%M', '%H:%M:%S']
        if self.instance.pk:
            self.fields['motivo_edicion'].required = True
        else:
            del self.fields['motivo_edicion']
        # Un catálogo inactivo puede conservarse en su registro histórico, pero
        # no se asigna a una nueva justificación ni a otra ficha.
        for campo, model in [('tipo_documento', TipoDocumento), ('tipo_operacion', TipoOperacion)]:
            anterior = getattr(self.instance, campo + '_id', None)
            self.fields[campo].queryset = model.objects.filter(Q(activo=True) | Q(pk=anterior))
        documento = self.fields['tipo_documento']
        documento.widget = BotonesDocumento()
        documento.empty_label = None
        documento.queryset = documento.queryset.order_by('codigo_externo', 'pk')
        documento.label_from_instance = lambda obj: obj.nombre
        configurar_busquedas(self, parametros or {})
        self.fields['fecha_recepcion'].help_text = 'Opcional. No se deduce de la fecha de movimiento ni de la captura.'

    def clean(self):
        data = super().clean()
        fecha = data.get('fecha_movimiento')
        # El periodo no se pide: se asigna por fecha. Al editar se conserva el
        # del registro salvo que se cambie la fecha y quede fuera de su rango.
        nuevo = not self.instance.periodo_id
        if fecha and (nuevo or ('fecha_movimiento' in self.changed_data and not contiene(self.instance.periodo, fecha))):
            periodo = periodo_para(fecha)
            if periodo is None:
                self.add_error(None, 'No hay periodos registrados. Cree uno en Gestión > Periodos.')
            else:
                self.instance.periodo = periodo
                if not contiene(periodo, fecha):
                    self.aviso_periodo = f'Ningún periodo contiene la fecha; se asignó {periodo.titulo}.'
        return data


class FiltroJustificaciones(forms.Form):
    regimen_laboral = forms.ChoiceField(label='Régimen laboral',required=False)
    agrupar_regimen = forms.BooleanField(label='Exportar Excel agrupado por régimen laboral',required=False)
    q = forms.CharField(label='Nombre, DNI, CUD u observaciones', required=False, max_length=250)
    trabajador = forms.ModelChoiceField(label='Trabajador', queryset=Trabajador.objects.all(), required=False)
    dni = forms.CharField(label='DNI (fragmento)', required=False, max_length=20)
    fecha = forms.DateField(label='Fecha de movimiento exacta', required=False)
    desde = forms.DateField(label='Movimiento desde', required=False)
    hasta = forms.DateField(label='Movimiento hasta', required=False)
    periodo = forms.ModelChoiceField(label='Periodo', queryset=PeriodoAsistencia.objects.all(), required=False)
    tipo_documento = forms.ModelMultipleChoiceField(label='Mostrar tipos de documento',
        queryset=TipoDocumento.objects.all(), required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Puede marcar varios. Sin seleccionar se muestran todos los documentos.')
    tipo_operacion = forms.ModelChoiceField(label='Tipo de operación', queryset=TipoOperacion.objects.all(), required=False)
    excluir_documentos = forms.ModelMultipleChoiceField(label='Excluir tipos de documento',
        queryset=TipoDocumento.objects.all(), required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Marque los documentos que no deben aparecer. Puede elegir varios.')
    excluir_operaciones = forms.ModelMultipleChoiceField(label='Excluir tipos de operación',
        queryset=TipoOperacion.objects.all(), required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Marque las operaciones que no deben aparecer. Puede elegir varias.')
    cud = forms.CharField(label='CUD (fragmento)', required=False, max_length=250)
    activo = forms.ChoiceField(label='Estado del trabajador', required=False,
        choices=[('', 'Todos'), ('1', 'Activos'), ('0', 'Inactivos')])
    estado = forms.ChoiceField(label='Estado del registro', required=False,
        choices=[('', 'Vigentes'), ('TODOS', 'Todos'), ('ANULADAS', 'Anuladas')])
    orden = forms.ChoiceField(label='Orden', required=False,
        choices=[('', 'Fecha de movimiento'), ('captura', 'Última captura')])

    def __init__(self, *args, grupo=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .regimenes import opciones_regimen
        self.fields['regimen_laboral'].choices=opciones_regimen()
        for field in self.fields.values():
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})
                field.input_formats = ['%Y-%m-%d', '%d/%m/%Y']
        if grupo:
            self.fields['tipo_operacion'].queryset = self.fields['tipo_operacion'].queryset.filter(grupo_especial=grupo)
            self.fields['excluir_operaciones'].queryset = self.fields['excluir_operaciones'].queryset.filter(grupo_especial=grupo)
        configurar_busquedas(self, self.data, modo='consulta', grupo=grupo)

    def clean(self):
        data = super().clean()
        if data.get('desde') and data.get('hasta') and data['desde'] > data['hasta']:
            self.add_error('hasta', 'La fecha hasta no puede ser anterior a desde.')
        return data


class AnulacionForm(forms.Form):
    motivo = forms.CharField(label='Motivo de anulación', max_length=2000, widget=forms.Textarea(attrs={'rows': 3}))
    version = forms.CharField(widget=forms.HiddenInput)


class FiltroEspecial(FiltroJustificaciones):
    final_desde = forms.DateField(label='Fecha final desde', required=False)
    final_hasta = forms.DateField(label='Fecha final hasta', required=False)
    def clean(self):
        data = super().clean()
        if data.get('final_desde') and data.get('final_hasta') and data['final_desde'] > data['final_hasta']:
            self.add_error('final_hasta', 'La fecha final hasta no puede ser anterior a desde.')
        return data
