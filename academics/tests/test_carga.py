"""Pruebas de los comandos de la prueba de escalamiento: preparar_carga y verificar_consistencia."""
import os
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, TransactionTestCase, override_settings

from academics.models import Calificacion, HistorialCalificacion
from academics.services import corregir_nota


def preparar(estudiantes=20, semilla=7):
    salida = StringIO()
    with mock.patch.dict(os.environ, {'CARGA_PASSWORD': 'clave-carga'}):
        call_command('preparar_carga', '--si-borrar-datos', estudiantes=estudiantes, coordinadores=2,
                     semilla=semilla, stdout=salida)
    return dict(linea.split('=', 1) for linea in salida.getvalue().splitlines() if '=' in linea)


def verificar(**opciones):
    salida = StringIO()
    call_command('verificar_consistencia', stdout=salida, stderr=StringIO(), **opciones)
    return salida.getvalue()


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PrepararCargaTests(TransactionTestCase):
    # Sin transacción envolvente: PostgreSQL no permite el TRUNCATE de flush dentro de la misma
    # transacción en que se insertaron filas con claves foráneas diferidas (llamar dos veces al comando).
    def test_exige_confirmacion(self):
        with self.assertRaises(CommandError):
            call_command('preparar_carga', stdout=StringIO())

    def test_misma_semilla_mismos_datos(self):
        primera = preparar()
        notas = list(Calificacion.objects.order_by('id').values_list('estudiante__codigo', 'asignatura__codigo',
                                                                     'nota', 'estado', 'intento'))
        segunda = preparar()
        self.assertEqual(primera['TOTAL_CALIFICACIONES'], segunda['TOTAL_CALIFICACIONES'])
        self.assertEqual(notas, list(Calificacion.objects.order_by('id').values_list(
            'estudiante__codigo', 'asignatura__codigo', 'nota', 'estado', 'intento')))

    def test_genera_cuentas_que_pueden_ingresar(self):
        datos = preparar(estudiantes=3)
        self.assertEqual(datos['TOTAL_ESTUDIANTES'], '6')  # 3 de la ficha + 3 sintéticos
        self.assertTrue(self.client.login(username='carga0003', password='clave-carga'))
        self.assertTrue(self.client.login(username='carga_coord02', password='clave-carga'))
        self.assertTrue(self.client.login(username='estudiante1', password='clave-carga'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class VerificarConsistenciaTests(TestCase):
    def setUp(self):
        self.datos = preparar()

    def test_datos_iniciales_consistentes(self):
        self.assertIn('Comprobación funcional correcta', verificar(correcciones=0))

    def test_correcciones_cuadran_con_el_historial(self):
        for cal in Calificacion.objects.filter(estado='DEFINITIVA')[:3]:
            nueva = Decimal('4.9') if cal.nota != Decimal('4.9') else Decimal('1.0')
            corregir_nota(cal.id, nueva, 'carga', None)
        self.assertIn('3 correcciones auditadas', verificar(correcciones=3))
        with self.assertRaises(CommandError):
            verificar(correcciones=4)  # el generador dice 4 y el historial tiene 3

    def test_detecta_nota_distinta_de_su_ultima_correccion(self):
        cal = Calificacion.objects.filter(estado='DEFINITIVA').first()
        HistorialCalificacion.objects.create(calificacion=cal, nota_anterior=cal.nota, nota_nueva='0.1', motivo='x')
        with self.assertRaises(CommandError):
            verificar()
