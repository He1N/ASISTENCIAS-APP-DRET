from datetime import date
from decimal import Decimal
from io import StringIO,BytesIO
from zipfile import ZipFile
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from .models import (CuentaVacacion,MovimientoVacacion,EnlaceVacacion,Justificacion,Trabajador,
    TipoDocumento,TipoOperacion,PeriodoAsistencia,HistorialCambio)
from .vacaciones import resumen
from .vacaciones_sync import sincronizar


class EnlaceVacacionesTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('sync','', 'clave-ficticia')
        self.worker=Trabajador.objects.create(apellidos_nombres='PERSONA SINTETICA',dni='00000234')
        self.account=CuentaVacacion.objects.create(nombre='PERSONA SINTETICA',dni='00000234',asignaciones={'2026':'2'})
        self.op=TipoOperacion.objects.create(nombre='Vacaciones prueba',codigo_externo='05',grupo_especial='VACACIONES',requiere_fecha_final=True)
        self.half=TipoOperacion.objects.create(nombre='Media jornada prueba',codigo_externo='32',grupo_especial='VACACIONES',requiere_fecha_final=False)
        self.doc=TipoDocumento.objects.first();self.period=PeriodoAsistencia.objects.get(titulo='Noviembre 2026')
    def source(self,**kwargs):
        values=dict(trabajador=self.worker,tipo_operacion=self.op,tipo_documento=self.doc,periodo=self.period,
            fecha_movimiento=date(2026,11,1),fecha_final=date(2026,11,3),created_by=self.user,updated_by=self.user,
            observaciones='MEMO DE PRUEBA')
        values.update(kwargs);return Justificacion.objects.create(**values)
    def test_alta_edicion_anulacion_y_saldo_negativo(self):
        j=self.source();self.assertEqual(resumen(self.account)['pendiente'],-1)
        for _ in range(2): j.save()
        self.assertEqual(MovimientoVacacion.objects.count(),1)
        j.fecha_final=date(2026,11,5);j.save()
        self.assertEqual(resumen(self.account)['usado'],5)
        j.anulada=True;j.save()
        self.assertEqual(resumen(self.account)['usado'],0)
        self.assertEqual(j.enlace_vacacion.movimiento.estado,'ANULADO')
    def test_media_jornada_y_intervalo_ambiguo(self):
        j=self.source(tipo_operacion=self.half,fecha_final=date(2026,11,1))
        self.assertEqual(resumen(self.account)['usado'],Decimal('.5'))
        j.fecha_final=date(2026,11,2);j.save()
        self.assertEqual(resumen(self.account)['usado'],0)
        self.assertEqual(EnlaceVacacion.objects.get(justificacion=j).estado,'PENDIENTE')
    def test_transferir_trabajador_y_cambiar_operacion(self):
        j=self.source()
        other=Trabajador.objects.create(apellidos_nombres='OTRA PERSONA',dni='00000235')
        j.trabajador=other;j.save()
        target=CuentaVacacion.objects.get(dni='00000235')
        self.assertEqual(target.asignaciones,{})
        self.assertEqual(resumen(self.account)['usado'],0)
        self.assertEqual(resumen(target)['pendiente'],-3)
        j.tipo_operacion=TipoOperacion.objects.create(nombre='Otra operación',requiere_fecha_final=False);j.save()
        self.assertEqual(resumen(target)['usado'],0)
    def test_identidad_ambigua_no_descuenta_y_reintento_resuelve(self):
        other=Trabajador.objects.create(apellidos_nombres='HOMONIMO',dni=self.worker.dni)
        j=self.source()
        self.assertFalse(MovimientoVacacion.objects.exists())
        self.assertEqual(j.enlace_vacacion.estado,'PENDIENTE')
        other.dni='00000235';other.save();j.save()
        self.assertEqual(resumen(self.account)['usado'],3)
    def test_equivalente_existente_no_se_duplica_y_otro_documento_igual_se_senala(self):
        m=MovimientoVacacion.objects.create(cuenta=self.account,codigo='05',inicio=date(2026,11,1),
            fin=date(2026,11,3),dias=3,observaciones='MEMO DE PRUEBA')
        j=self.source()
        self.assertEqual(j.enlace_vacacion.movimiento_id,m.pk)
        duplicate=self.source()
        self.assertEqual(duplicate.enlace_vacacion.estado,'PENDIENTE')
        self.assertEqual(MovimientoVacacion.objects.count(),1)
        self.assertEqual(resumen(self.account)['usado'],3)
    def test_transaccion_no_deja_justificacion_sin_consumo_ante_error(self):
        with patch('control.vacaciones_sync.MovimientoVacacion.save',side_effect=RuntimeError('prueba')):
            with self.assertRaises(RuntimeError): self.source()
        self.assertFalse(Justificacion.objects.exists());self.assertFalse(EnlaceVacacion.objects.exists())
    def test_conciliacion_historica_conserva_ajustes_y_es_idempotente(self):
        with patch('control.vacaciones_sync.sincronizar'):
            j=self.source(tipo_operacion=self.half,fecha_final=date(2026,11,1))
            suspended=self.source(fecha_movimiento=None,fecha_final=None,fuente='EXCEL')
        m=MovimientoVacacion.objects.create(cuenta=self.account,codigo='05',inicio=date(2026,11,1),
            fin=date(2026,11,1),dias=Decimal('.5'),observaciones=j.observaciones)
        initial=m.updated_at
        call_command('conciliar_vacaciones',periodo=self.period.pk,stdout=StringIO())
        self.assertFalse(EnlaceVacacion.objects.exists())
        for _ in range(2):
            call_command('conciliar_vacaciones',periodo=self.period.pk,confirmar=True,usuario=self.user.username,stdout=StringIO())
        self.assertEqual(EnlaceVacacion.objects.count(),2)
        self.assertEqual(EnlaceVacacion.objects.get(justificacion=j).estado,'SINCRONIZADO')
        self.assertEqual(EnlaceVacacion.objects.get(justificacion=suspended).estado,'EXCEPCION')
        self.assertEqual(MovimientoVacacion.objects.count(),1)
        m.refresh_from_db();self.assertEqual(m.updated_at,initial)
        suspended.fecha_movimiento=date(2026,11,4);suspended.fecha_final=date(2026,11,5);suspended.save()
        self.assertEqual(resumen(self.account)['usado'],Decimal('.5'))
        from .vacaciones_word import generar_docx
        text=ZipFile(BytesIO(generar_docx(self.account,2026,'informe'))).read('word/document.xml').decode()
        self.assertNotIn('Consultas, registro',text)
        self.assertNotIn('OBSERVACIONES',text)
        self.assertTrue(EnlaceVacacion.objects.get(justificacion=suspended).observaciones)
    def ruta(self,m,accion='editar'):
        return reverse(f'vacacion_movimiento_{accion}',args=[m.cuenta_id,m.pk])
    def datos_vinculados(self,m,**extra):
        form=self.client.get(self.ruta(m)).context['form']
        data={k:form[k].value() if form[k].value() is not None else '' for k in form.fields}
        data.update(motivo='Corrección de prueba',**extra);return data
    def test_editar_enlazado_abre_formulario_y_actualiza_ambos(self):
        j=self.source();m=j.enlace_vacacion.movimiento;self.client.force_login(self.user)
        self.assertContains(self.client.get(self.ruta(m)),'Motivo del cambio')
        r=self.client.post(self.ruta(m),self.datos_vinculados(m,fin='2026-11-05',observaciones='CORREGIDO',cud='00123',periodo='2025'))
        self.assertRedirects(r,reverse('vacacion_ficha',args=[self.account.pk]))
        j.refresh_from_db();m.refresh_from_db()
        self.assertEqual((j.fecha_final,j.observaciones,j.cud),(date(2026,11,5),'CORREGIDO','00123'))
        self.assertEqual((m.fin,m.dias,m.observaciones,m.cud,m.periodo,m.estado),(date(2026,11,5),5,'CORREGIDO','00123','2025','VIGENTE'))
        self.assertEqual(MovimientoVacacion.objects.count(),1);self.assertEqual(resumen(self.account)['usado'],5)
        audit=HistorialCambio.objects.get(entidad='justificacion',accion='editar')
        self.assertEqual(audit.cambios['motivo_edicion']['despues'],'Corrección de prueba')
        j.save();m.refresh_from_db();self.assertEqual(m.periodo,'2025')  # otra sincronización lo conserva
    def test_editar_enlazado_sin_cambios_conserva_cud_de_cada_registro(self):
        j=self.source(cud='J-01');m=j.enlace_vacacion.movimiento;self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.ruta(m),self.datos_vinculados(m)).status_code,302)
        m.refresh_from_db();j.refresh_from_db();self.assertEqual((j.cud,m.cud or ''),('J-01',''))
        self.assertEqual(resumen(self.account)['usado'],3)
    def test_editar_enlazado_valida_y_no_modifica_consumo(self):
        j=self.source();m=j.enlace_vacacion.movimiento;self.client.force_login(self.user)
        half=self.half.pk
        for extra,campo in [(dict(fin='2026-10-30'),'fin'),(dict(fin=''),'fin'),(dict(tipo_operacion=half),'fin'),
                            (dict(version='vieja'),'__all__')]:
            r=self.client.post(self.ruta(m),self.datos_vinculados(m)|extra)
            self.assertIn(campo,r.context['form'].errors)
        r=self.client.post(self.ruta(m),self.datos_vinculados(m)|{'motivo':''});self.assertIn('motivo',r.context['form'].errors)
        self.assertEqual(resumen(self.account)['usado'],3)
        self.client.post(self.ruta(m),self.datos_vinculados(m,tipo_operacion=half,fin=''))
        self.assertEqual(resumen(self.account)['usado'],Decimal('.5'))
    def test_anular_editar_anulado_y_reactivar_desde_el_control(self):
        j=self.source();m=j.enlace_vacacion.movimiento;self.client.force_login(self.user);url=self.ruta(m,'eliminar')
        r=self.client.get(url);self.assertNotContains(r,'Eliminar permanentemente')
        self.assertContains(self.client.post(url,{'version':'vieja'}),'Los datos cambiaron')
        self.client.post(url,{'version':r.context['version'],'accion':'permanente','confirmar':'ELIMINAR','motivo':'x'})
        self.assertEqual(resumen(self.account)['usado'],3)
        self.assertEqual(self.client.post(url,{'version':r.context['version']}).status_code,302)
        j.refresh_from_db();self.assertTrue(j.anulada);self.assertTrue(j.motivo_anulacion);self.assertEqual(j.anulada_by,self.user)
        self.assertEqual(resumen(self.account)['usado'],0)
        self.assertRedirects(self.client.get(url),reverse('vacacion_ficha',args=[self.account.pk]))
        self.client.post(self.ruta(m),self.datos_vinculados(m,observaciones='SUSPENDIDO',fin='2026-11-02'))
        m.refresh_from_db();self.assertEqual((m.estado,m.observaciones,m.dias),('ANULADO','SUSPENDIDO',2))
        self.client.post(self.ruta(m),self.datos_vinculados(m,estado='VIGENTE'))
        j.refresh_from_db();m.refresh_from_db()
        self.assertFalse(j.anulada);self.assertEqual(j.motivo_anulacion,'');self.assertIsNone(j.anulada_at)
        self.assertEqual(m.estado,'VIGENTE');self.assertEqual(resumen(self.account)['usado'],2)
        self.assertTrue(HistorialCambio.objects.filter(entidad='justificacion',accion='reactivar').exists())
    def test_enlazado_respeta_permisos_y_operacion_ajena(self):
        from django.contrib.auth.models import Permission
        j=self.source();m=j.enlace_vacacion.movimiento
        u=get_user_model().objects.create_user('limitado',password='clave-ficticia')
        def dar(*codes): u.user_permissions.add(*Permission.objects.filter(codename__in=codes));self.client.force_login(get_user_model().objects.get(pk=u.pk))
        dar('view_cuentavacacion','change_cuentavacacion')
        for accion in ('editar','eliminar'):
            self.assertContains(self.client.post(self.ruta(m,accion),{'version':'x'}),'no tiene permiso para cambiarlo')
        dar('change_justificacion')
        self.client.post(self.ruta(m),self.datos_vinculados(m,estado='ANULADO'))
        j.refresh_from_db();self.assertFalse(j.anulada)
        j.tipo_operacion=TipoOperacion.objects.create(nombre='Otra operación',requiere_fecha_final=False);j.save()
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.ruta(m)),'ya no es de vacaciones')
    def test_formulario_web_informa_descontado_y_anula(self):
        self.client.force_login(self.user)
        r=self.client.post(reverse('justificacion_nueva'),dict(trabajador=self.worker.pk,periodo=self.period.pk,
            tipo_documento=self.doc.pk,tipo_operacion=self.op.pk,fecha_movimiento='2026-11-01',fecha_final='2026-11-03'))
        self.assertEqual(r.status_code,302)
        j=Justificacion.objects.get();self.assertEqual(resumen(self.account)['usado'],3)
        self.assertContains(self.client.get(reverse('justificacion_detalle',args=[j.pk])),'Sincronizado')
        r=self.client.post(reverse('justificacion_anular',args=[j.pk]),dict(version=j.updated_at.isoformat(),motivo='Prueba de anulación'))
        self.assertEqual(r.status_code,302);self.assertEqual(resumen(self.account)['usado'],0)
    def test_practicante_no_se_ofrece_en_control_de_vacaciones(self):
        self.client.force_login(self.user)
        r=self.client.get(reverse('vacacion_lista'))
        self.assertNotContains(r,'PRACTICANTE');self.assertContains(r,'DEC. LEG. 276')
        self.assertContains(self.client.get(reverse('consultas')),'PRACTICANTE')
    def test_pendiente_por_anio_sigue_a_las_asignaciones(self):
        self.client.force_login(self.user)
        otra=CuentaVacacion.objects.create(nombre='OTRA FICHA',dni='00000999',asignaciones={'2025':'30','2026':'30','2027':None,'2028':'0'})
        CuentaVacacion.objects.create(nombre='ELIMINADA',dni='00000998',asignaciones={'2029':'30'},eliminada=True)
        MovimientoVacacion.objects.create(cuenta=otra,codigo='05',dias=35,inicio=date(2026,1,1),fin=date(2026,2,4))
        lista=reverse('vacacion_lista');r=self.client.get(lista)
        self.assertEqual(r.context['anios_pendientes'],['2025','2026'])
        fila=next(f for f in r.context['filas'] if f['cuenta']==otra)
        self.assertEqual(fila['pendientes'],[('2025',0),('2026',25)])
        propia=next(f for f in r.context['filas'] if f['cuenta']==self.account)
        self.assertEqual(propia['pendientes'],[('2025',None),('2026',2)])
        self.assertContains(self.client.get(reverse('vacacion_ficha',args=[self.account.pk])),'sin asignar')
        otra.asignaciones['2027']='30';otra.save()  # un año nuevo aparece sin tocar el código
        self.assertContains(self.client.get(lista),'Días pendientes de 2027')
        self.assertContains(self.client.get(reverse('vacacion_ficha',args=[otra.pk])),'Pendiente 2027')
    def test_excel_trae_pendiente_de_cada_anio_sin_mover_datos_historicos(self):
        from openpyxl import load_workbook
        self.client.force_login(self.user)
        CuentaVacacion.objects.all().delete()
        c=CuentaVacacion.objects.create(nombre='FICHA HISTORICA',dni='00000777',regimen_laboral='CAS',
            asignaciones={'2022':'29','2023':'30','2024':'30','2025':'30','2026':'30','2027':None},
            origen={'valores':{'19':7,'20':8,'27':9,'28':24,'30':100,'31':0,'33':'NOTA'}})
        CuentaVacacion.objects.create(nombre='SIN 2026',dni='00000778',regimen_laboral='CAS',asignaciones={'2025':'30'})
        MovimientoVacacion.objects.create(cuenta=c,codigo='05',dias=108,inicio=date(2026,1,1),fin=date(2026,4,18))
        url=reverse('vacacion_exportar')
        data=self.client.get(url).content
        ws=load_workbook(BytesIO(data),data_only=True)['Resumen'];formulas=load_workbook(BytesIO(data))['Resumen']
        self.assertEqual([x.value for x in ws['T4:X4'][0]],[2022,2023,2024,2025,2026])
        fila=next(r for r in range(5,7) if ws[f'A{r}'].value=='00000777')
        self.assertEqual([x.value for x in ws[f'T{fila}:X{fila}'][0]],[0,0,0,11,30])
        self.assertEqual(formulas[f'X{fila}'].value,f'=MAX(0,L{fila}-MAX(0,R{fila}-SUM(H{fila}:K{fila})))')
        self.assertIn('T2:X2',[str(m) for m in ws.merged_cells.ranges]);self.assertEqual(ws['T2'].value,'Pendientes')
        # Bloque histórico: mismas cifras, desplazadas con sus títulos y fórmulas.
        self.assertEqual((ws['Y4'].value,ws[f'Y{fila}'].value,ws[f'Z{fila}'].value),(2022,7,8))
        self.assertEqual(formulas[f'AH{fila}'].value,f'=SUM(Y{fila}:AG{fila})')
        self.assertEqual(ws.auto_filter.ref,'A4:AM6')
        libro=load_workbook(BytesIO(self.client.get(url,{'agrupar_regimen':'1'}).content),data_only=True)['CAS']
        self.assertEqual([x.value for x in libro[3]][6:],[f'Pendiente {y}' for y in range(2022,2027)])
        self.assertEqual([x.value for x in libro[4]][6:],[0,0,0,11,30])
        self.assertEqual([x.value for x in libro[5]][6:],[None,None,None,30,None])
        self.assertEqual([x.value for x in libro[6]][6:],[0,0,0,41,30])
