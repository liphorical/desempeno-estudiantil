"""Pruebas de observabilidad (RA8): request_id, registros JSON, métricas, salud y 503 ante caída de la base."""
import json
import logging
from unittest import mock

from django.db import OperationalError
from django.test import SimpleTestCase

from academics.observabilidad import FiltroSolicitud, FormatoJSON, request_id_actual

from .base import ApiConDatosDePrueba


class RequestIdTests(ApiConDatosDePrueba):
    def test_genera_request_id_si_no_llega(self):
        self.como('estudiante1')
        r = self.client.get('/api/perfil/')
        self.assertRegex(r['X-Request-ID'], r'^[0-9a-f]{32}$')

    def test_conserva_el_request_id_de_nginx(self):
        self.como('estudiante1')
        r = self.client.get('/api/perfil/', HTTP_X_REQUEST_ID='abc123-nginx')
        self.assertEqual(r['X-Request-ID'], 'abc123-nginx')

    def test_registro_de_la_solicitud_lleva_request_id_y_datos(self):
        lineas = []

        class Captura(logging.Handler):
            def emit(self, registro):
                lineas.append(json.loads(FormatoJSON().format(registro)))

        captura = Captura(level=logging.INFO)
        captura.addFilter(FiltroSolicitud())  # el mismo filtro que usa la configuración real
        registrador = logging.getLogger('academics.solicitudes')
        nivel_anterior = registrador.level
        registrador.addHandler(captura)
        registrador.setLevel(logging.INFO)
        try:
            self.como('estudiante1')
            self.client.get('/api/perfil/', HTTP_X_REQUEST_ID='rid-prueba')
        finally:
            registrador.removeHandler(captura)
            registrador.setLevel(nivel_anterior)

        linea = lineas[-1]
        self.assertEqual(linea['mensaje'], 'solicitud')
        self.assertEqual(linea['request_id'], 'rid-prueba')
        self.assertEqual((linea['ruta'], linea['estado'], linea['usuario']), ('api/perfil/', 200, 'estudiante1'))
        self.assertIsInstance(linea['duracion_ms'], float)
        self.assertEqual(request_id_actual.get(), '-')  # se limpia al terminar la solicitud

    def test_correccion_registrada_sin_valores_de_nota(self):
        self.como('coordinacion')
        with self.assertLogs('academics.services', level='INFO') as registros:
            self.client.patch('/api/calificaciones/1/', {'nota': '4.0', 'motivo': 'x'}, format='json')
        registro = registros.records[-1]
        self.assertEqual((registro.calificacion_id, registro.corregido_por), (1, 'coordinacion'))
        # Ni la nota anterior (2,0) ni la nueva (4,0) aparecen en el registro.
        texto = FormatoJSON().format(registro)
        self.assertNotIn('4.0', texto)
        self.assertNotIn('2.0', texto)


class FormatoJSONTests(SimpleTestCase):
    def test_linea_json_con_campos_extra(self):
        token = request_id_actual.set('rid-123')
        try:
            registro = logging.makeLogRecord({'name': 'x', 'levelname': 'INFO', 'msg': 'hola', 'ruta': 'api/perfil/'})
            FiltroSolicitud().filter(registro)
            datos = json.loads(FormatoJSON().format(registro))
        finally:
            request_id_actual.reset(token)
        self.assertEqual((datos['mensaje'], datos['request_id'], datos['ruta']), ('hola', 'rid-123', 'api/perfil/'))
        self.assertIn('trace_id', datos)


class MetricasYSaludTests(ApiConDatosDePrueba):
    def test_metricas_por_ruta_y_clase(self):
        self.como('estudiante1')
        self.client.get('/api/perfil/')
        self.client.get('/api/tablero/')  # 403
        texto = self.client.get('/metrics').content.decode()
        self.assertIn('app_solicitudes_total{estado="200",metodo="GET",ruta="api/perfil/"}', texto)
        self.assertIn('app_duracion_segundos_bucket{clase="2xx",le="0.3",metodo="GET",ruta="api/perfil/"}', texto)
        self.assertIn('app_accesos_denegados_total{estado="403"}', texto)

    def test_metricas_no_crean_una_serie_por_id(self):
        self.como('coordinacion')
        self.client.patch('/api/calificaciones/1/', {'nota': '4.0', 'motivo': 'x'}, format='json')
        texto = self.client.get('/metrics').content.decode()
        self.assertIn('ruta="api/calificaciones/<int:pk>/"', texto)
        self.assertNotIn('ruta="api/calificaciones/1/"', texto)

    def test_salud(self):
        r = self.client.get('/salud/')
        self.assertEqual((r.status_code, r.json()['base_de_datos']), (200, 'ok'))

    def test_salud_con_base_caida(self):
        with mock.patch('academics.observabilidad.connection.cursor', side_effect=OperationalError('caída')):
            r = self.client.get('/salud/')
        self.assertEqual(r.status_code, 503)


class BaseCaidaTests(ApiConDatosDePrueba):
    def test_api_responde_503_con_request_id(self):
        self.como('estudiante1')
        with mock.patch('academics.views.calcular_perfil', side_effect=OperationalError('conexión rechazada')), \
                self.assertLogs('academics.solicitudes', level='ERROR') as registros:
            r = self.client.get('/api/perfil/', HTTP_X_REQUEST_ID='rid-fallo')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['request_id'], 'rid-fallo')
        self.assertEqual(r['Retry-After'], '30')
        self.assertIn('Base de datos no disponible', registros.output[0])
        texto = self.client.get('/metrics').content.decode()
        self.assertRegex(texto, r'app_errores_base_datos_total \d')

    def test_web_muestra_pagina_503_con_codigo(self):
        self.client.login(username='estudiante1', password='clave-de-prueba-123')
        with mock.patch('academics.views_web.calcular_perfil', side_effect=OperationalError('caída')), \
                self.assertLogs('academics.solicitudes', level='ERROR'):
            r = self.client.get('/perfil/', HTTP_X_REQUEST_ID='rid-web')
        self.assertEqual(r.status_code, 503)
        self.assertContains(r, 'rid-web', status_code=503)
