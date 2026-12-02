"""Pruebas de la interfaz web (plantillas Django): mismo caso de la ficha y permisos."""
from django.core.management import call_command
from django.test import TestCase, override_settings

from academics.models import Calificacion, HistorialCalificacion

from .base import CLAVE


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InterfazWebTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('cargar_datos_prueba', password=CLAVE, verbosity=0)

    def ingresar(self, usuario):
        self.assertTrue(self.client.login(username=usuario, password=CLAVE))

    def test_sin_sesion_redirige_al_ingreso(self):
        for url in ('/', '/perfil/', '/tablero/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r['Location'].startswith('/cuentas/ingresar/'))

    def test_formulario_de_ingreso(self):
        r = self.client.post('/cuentas/ingresar/', {'username': 'estudiante1', 'password': CLAVE})
        self.assertRedirects(r, '/', fetch_redirect_response=False)
        self.client.logout()
        r = self.client.post('/cuentas/ingresar/', {'username': 'estudiante1', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos')

    def test_inicio_redirige_segun_rol(self):
        self.ingresar('estudiante1')
        self.assertRedirects(self.client.get('/'), '/perfil/')
        self.ingresar('coordinacion')
        self.assertRedirects(self.client.get('/'), '/tablero/')

    def test_perfil_muestra_el_caso_de_la_ficha(self):
        self.ingresar('estudiante1')
        r = self.client.get('/perfil/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('etiqueta-fortaleza">Programación', html)       # Programación destacada
        self.assertIn('Refuerzo · nivel 1', html)                      # Matemáticas con ruta
        self.assertIn('RN-05 y RN-08 nivel 1: el promedio 3,00', html) # regla que la sustenta
        self.assertIn('Álgebra Lineal (2024-1): 2,0 con 2 créditos', html)
        self.assertIn('Cálculo Diferencial (2024-2): 3,5 con 4 créditos', html)
        self.assertIn('Sin calificaciones definitivas suficientes', html)  # Humanidades
        self.assertIn('id="datos-perfil"', html)                       # datos para Chart.js
        self.assertNotIn('Corregir', html)                             # el estudiante no corrige

    def test_estudiante_no_abre_expediente_ajeno_ni_tablero(self):
        self.ingresar('estudiante2')
        self.assertEqual(self.client.get('/perfil/?estudiante=1').status_code, 404)
        self.assertEqual(self.client.get('/tablero/').status_code, 403)
        r = self.client.get('/perfil/')
        self.assertContains(r, '20241002')
        self.assertNotContains(r, '20241001')

    def test_estudiante_no_puede_corregir(self):
        self.ingresar('estudiante1')
        r = self.client.post('/calificaciones/1/corregir/', {'nota': '5.0', 'motivo': 'x'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(str(Calificacion.objects.get(pk=1).nota), '2.0')

    def test_tablero_filtra_por_facultad_y_programa(self):
        self.ingresar('coordinacion')
        r = self.client.get('/tablero/?facultad=2')
        self.assertContains(r, 'Gómez')       # Bruno (Ciencias y Educación)
        self.assertNotContains(r, 'Pérez')    # Ana (Ingeniería)
        self.assertEqual(r.context['tablero']['totales'], {'estudiantes': 1, 'cantidad_notas': 2})
        r = self.client.get('/tablero/?programa=1')
        self.assertContains(r, 'Pérez')
        self.assertNotContains(r, 'Rojas')
        self.assertContains(r, 'id="datos-tablero"')

    def test_tablero_ignora_filtros_invalidos(self):
        self.ingresar('coordinacion')
        r = self.client.get('/tablero/?facultad=abc')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['tablero']['totales']['estudiantes'], 3)

    def test_coordinacion_corrige_y_el_perfil_cambia(self):
        self.ingresar('coordinacion')
        r = self.client.post('/calificaciones/1/corregir/', {'nota': '4.0', 'motivo': 'Error de digitación'},
                             follow=True)
        self.assertContains(r, 'corregida a 4,0')
        self.assertContains(r, 'antes 2,0')
        self.assertEqual(HistorialCalificacion.objects.filter(calificacion_id=1).count(), 1)
        mate = next(a for a in r.context['perfil']['areas'] if a['area'] == 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 22 / 6)
        self.assertFalse(mate['requiere_refuerzo'])

        # Repetir la corrección no duplica el historial.
        r = self.client.post('/calificaciones/1/corregir/', {'nota': '4.0', 'motivo': 'otra vez'}, follow=True)
        self.assertContains(r, 'ya tiene esa nota')
        self.assertEqual(HistorialCalificacion.objects.filter(calificacion_id=1).count(), 1)

    def test_correccion_invalida(self):
        self.ingresar('coordinacion')
        r = self.client.post('/calificaciones/1/corregir/', {'nota': '7', 'motivo': 'x'}, follow=True)
        self.assertContains(r, 'No se registró la corrección')
        self.assertEqual(str(Calificacion.objects.get(pk=1).nota), '2.0')

    def test_perfil_en_fecha_anterior(self):
        self.ingresar('coordinacion')
        self.client.post('/calificaciones/1/corregir/', {'nota': '4.0', 'motivo': 'x'})
        r = self.client.get('/perfil/?estudiante=1&fecha=2025-01-01')
        self.assertContains(r, 'Perfil reconstruido')
        mate = next(a for a in r.context['perfil']['areas'] if a['area'] == 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 3.0)
        self.assertNotContains(r, '>Corregir<')  # no se corrige sobre una vista histórica

    def test_cerrar_sesion(self):
        self.ingresar('estudiante1')
        self.assertRedirects(self.client.post('/cuentas/salir/'), '/cuentas/ingresar/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/perfil/').status_code, 302)
