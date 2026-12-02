"""Pruebas de seguridad (RA9). La amenaza principal es el acceso a expedientes ajenos (docs/seguridad.md)."""
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, SimpleTestCase, override_settings

from academics.models import Calificacion, Estudiante, HistorialCalificacion
from config.seguridad import validar_clave_secreta

from .base import CLAVE, ApiConDatosDePrueba

INYECCIONES = ["2024-1' OR '1'='1", "2024-1'; DROP TABLE academics_calificacion; --", '" OR ""="', '1 OR 1=1']


class AccesoAExpedientesAjenosTests(ApiConDatosDePrueba):
    """Amenaza A1: un estudiante enumera ids para leer el expediente de otro (IDOR)."""

    def test_enumeracion_por_la_api(self):
        self.como('estudiante2')
        propio = Estudiante.objects.get(user__username='estudiante2').id
        ultimo = Estudiante.objects.order_by('-id').first().id
        respuestas = {i: self.client.get(f'/api/perfil/?estudiante_id={i}') for i in range(0, ultimo + 5)}
        con_datos = {i for i, r in respuestas.items() if r.status_code == 200}
        self.assertEqual(con_datos, {propio})
        self.assertTrue(all(r.status_code == 404 for i, r in respuestas.items() if i != propio))
        # El 404 de un expediente existente es idéntico al de uno inexistente: no revela cuáles existen.
        self.assertEqual(respuestas[1].json(), respuestas[ultimo + 4].json())

    def test_enumeracion_por_la_web(self):
        self.client.login(username='estudiante2', password=CLAVE)
        propio = Estudiante.objects.get(user__username='estudiante2').id
        codigos = {i: self.client.get(f'/perfil/?estudiante={i}').status_code for i in range(1, 8)}
        self.assertEqual({i for i, c in codigos.items() if c == 200}, {propio})

    def test_estudiante_no_modifica_notas_ni_entra_al_admin(self):
        self.como('estudiante1')
        self.assertEqual(self.client.patch('/api/calificaciones/1/', {'nota': '5.0', 'motivo': 'x'},
                                           format='json').status_code, 403)
        self.assertEqual(str(Calificacion.objects.get(pk=1).nota), '2.0')
        self.client.credentials()
        self.client.login(username='estudiante1', password=CLAVE)
        r = self.client.get('/admin/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/admin/login/', r['Location'])


class InyeccionSQLTests(ApiConDatosDePrueba):
    """Las entradas llegan al ORM como parámetros: una inyección no cambia la consulta."""

    def test_filtro_cohorte_del_tablero(self):
        self.como('coordinacion')
        for carga in INYECCIONES:
            with self.subTest(carga=carga):
                r = self.client.get('/api/tablero/', {'cohorte': carga})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()['totales'], {'estudiantes': 0, 'cantidad_notas': 0})
        self.assertEqual(Calificacion.objects.count(), 11)  # la tabla sigue ahí

    def test_parametros_numericos_y_de_fecha_rechazan_texto(self):
        for carga in INYECCIONES:
            with self.subTest(carga=carga):
                self.como('coordinacion')
                self.assertEqual(self.client.get('/api/tablero/', {'facultad': carga}).status_code, 400)
                self.assertEqual(self.client.get('/api/perfil/', {'estudiante_id': carga}).status_code, 400)
                self.como('estudiante1')
                self.assertEqual(self.client.get('/api/perfil/', {'fecha': carga}).status_code, 400)

    def test_motivo_se_guarda_literal(self):
        self.como('coordinacion')
        carga = "x'); DELETE FROM academics_historialcalificacion; --"
        self.client.patch('/api/calificaciones/1/', {'nota': '4.0', 'motivo': carga}, format='json')
        self.assertEqual(HistorialCalificacion.objects.get().motivo, carga)


class CSRFTests(ApiConDatosDePrueba):
    """Una página maliciosa no puede corregir notas usando la sesión abierta de la coordinación."""

    def test_formulario_web_sin_token(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.login(username='coordinacion', password=CLAVE)
        r = cliente.post('/calificaciones/1/corregir/', {'nota': '0.0', 'motivo': 'ataque'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(str(Calificacion.objects.get(pk=1).nota), '2.0')

    def test_api_con_sesion_sin_token(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.login(username='coordinacion', password=CLAVE)
        r = cliente.patch('/api/calificaciones/1/', '{"nota": "0.0", "motivo": "ataque"}',
                          content_type='application/json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(str(Calificacion.objects.get(pk=1).nota), '2.0')


class CookiesYCabecerasTests(ApiConDatosDePrueba):
    def test_cookies_de_sesion_y_csrf_no_accesibles_desde_javascript(self):
        cliente = Client()
        cliente.get('/cuentas/ingresar/')
        r = cliente.post('/cuentas/ingresar/', {'username': 'estudiante1', 'password': CLAVE})
        self.assertTrue(r.cookies['sessionid']['httponly'])
        self.assertTrue(cliente.cookies['csrftoken']['httponly'])
        self.assertEqual(r.cookies['sessionid']['samesite'], 'Lax')
        self.assertEqual(r.cookies['sessionid']['max-age'], 8 * 60 * 60)

    def test_cabeceras_de_django(self):
        r = self.client.get('/cuentas/ingresar/')
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')

    @override_settings(DEBUG=False)
    def test_error_no_revela_detalles(self):
        r = self.client.get('/no-existe/')
        self.assertEqual(r.status_code, 404)
        self.assertNotIn(b'Traceback', r.content)
        self.assertNotIn(b'urlpatterns', r.content)


class ClaveSecretaTests(SimpleTestCase):
    def test_rechaza_claves_publicas_cortas_o_vacias(self):
        for clave in ('', 'corta', 'django-insecure-dev-key-change-in-production',
                      'cambia-esta-clave-secreta-larga-y-aleatoria-minimo-50-caracteres'):
            with self.subTest(clave=clave), self.assertRaises(ImproperlyConfigured):
                validar_clave_secreta(clave, depuracion=False)

    def test_acepta_clave_aleatoria_y_modo_desarrollo(self):
        validar_clave_secreta('x' * 50, depuracion=False)
        validar_clave_secreta('', depuracion=True)
