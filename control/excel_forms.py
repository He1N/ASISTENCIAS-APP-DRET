from django import forms
from django.conf import settings
from openpyxl.utils import column_index_from_string
from .xlsx_parser import CAMPOS, limite_archivo_texto


class SubirExcelForm(forms.Form):
    """Solo se pide el archivo. El resto sirve si no se reconocen los títulos."""
    archivo = forms.FileField(label='Archivo de Excel')
    encabezado = forms.IntegerField(label='Fila de los títulos', min_value=1, max_value=50, required=False)
    primera_fila = forms.IntegerField(label='Primera fila con datos', min_value=2, max_value=100, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['archivo'].widget.attrs['accept'] = '.xlsx'
        self.limite = limite_archivo_texto()
        for key, nombre in CAMPOS.items():
            self.fields['col_' + key] = forms.CharField(label=nombre, required=False, max_length=2)

    def clean_archivo(self):
        file = self.cleaned_data['archivo']
        if not file.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('El archivo debe ser .xlsx. En Excel use Guardar como > Libro de Excel.')
        if file.size > settings.XLSX_UPLOAD_MAX_BYTES:
            raise forms.ValidationError(f'El archivo supera el límite de {self.limite}.')
        return file

    def clean(self):
        data = super().clean()
        if data.get('encabezado') and data.get('primera_fila') and data['primera_fila'] <= data['encabezado']:
            self.add_error('primera_fila', 'Los datos deben empezar después de los títulos.')
        for key in CAMPOS:
            value = data.get('col_' + key)
            if value:
                try:
                    if not value.isalpha() or column_index_from_string(value.upper()) > 64:
                        raise ValueError
                except ValueError:
                    self.add_error('col_' + key, 'Use una letra de columna entre A y BL.')
        return data


class SeleccionarHojaForm(forms.Form):
    hoja = forms.ChoiceField(label='Hoja', widget=forms.RadioSelect)

    def __init__(self, *args, hojas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['hoja'].choices = [(key, f'{key.strip()} ({len(value["filas"])} registros)') for key, value in hojas.items() if value.get('filas')]
