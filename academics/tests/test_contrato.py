"""Pruebas de contrato: forma de las respuestas y códigos de estado de la API.

Si cambia un nombre de campo o un tipo, estas pruebas fallan antes de romper la interfaz.
"""
from .base import ApiConDatosDePrueba

NUM = (int, float)
OPC_NUM = (int, float, type(None))
OPC_STR = (str, type(None))

CONTRATO_PERFIL = {
    'fecha_consulta': OPC_STR, 'regla_aplicada': dict, 'fortalezas': list,
    'areas_con_refuerzo': list, 'areas': list, 'periodos': list, 'historial': list, 'estudiante': dict,
}
CONTRATO_REGLA = {
    'id': (int, type(None)), 'descripcion': str, 'umbral_refuerzo': NUM, 'umbral_fortaleza': NUM,
    'umbral_nivel2': NUM, 'vigente_desde': OPC_STR,
}
CONTRATO_AREA_PERFIL = {
    'area': str, 'promedio': OPC_NUM, 'promedio_mostrado': OPC_STR, 'creditos': int, 'cantidad_notas': int,
    'requiere_refuerzo': bool, 'es_fortaleza': bool, 'nivel_ruta': (int, type(None)), 'actividades': list,
    'regla': str, 'notas_usadas': list, 'intentos_anteriores': list, 'observacion': OPC_STR,
}
CONTRATO_NOTA = {
    'calificacion_id': int, 'asignatura': str, 'periodo': str, 'nota': NUM, 'creditos': int, 'intento': int,
}
CONTRATO_PERIODO = {
    'periodo': str, 'promedio': OPC_NUM, 'promedio_mostrado': OPC_STR, 'creditos': int,
    'cantidad_notas': int, 'asignaturas_cursadas': int,
}
CONTRATO_CALIFICACION = {
    'id': int, 'asignatura': int, 'asignatura_nombre': str, 'asignatura_codigo': str, 'creditos': int,
    'periodo': int, 'periodo_nombre': str, 'nota': OPC_STR, 'estado': str, 'intento': int, 'updated_at': str,
}
CONTRATO_ESTUDIANTE = {
    'id': int, 'codigo': str, 'nombre': str, 'programa': OPC_STR, 'facultad': OPC_STR, 'cohorte': str,
}
CONTRATO_TABLERO = {'filtros': dict, 'totales': dict, 'areas': list}
CONTRATO_AREA_TABLERO = {
    'area': str, 'promedio': OPC_NUM, 'promedio_mostrado': OPC_STR, 'estudiantes': int, 'cantidad_notas': int,
}


class ContratoTests(ApiConDatosDePrueba):
    def assertCumple(self, objeto, contrato, ruta='respuesta'):
        self.assertEqual(set(objeto), set(contrato), f'{ruta}: campos distintos al contrato')
        for campo, tipos in contrato.items():
            self.assertIsInstance(objeto[campo], tipos, f'{ruta}.{campo} = {objeto[campo]!r}')

    def test_contrato_perfil(self):
        self.como('estudiante1')
        r = self.client.get('/api/perfil/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/json')
        cuerpo = r.json()
        self.assertCumple(cuerpo, CONTRATO_PERFIL)
        self.assertCumple(cuerpo['regla_aplicada'], CONTRATO_REGLA, 'regla_aplicada')
        self.assertCumple(cuerpo['estudiante'], CONTRATO_ESTUDIANTE, 'estudiante')
        for area in cuerpo['areas']:
            self.assertCumple(area, CONTRATO_AREA_PERFIL, 'areas[]')
            for nota in area['notas_usadas'] + area['intentos_anteriores']:
                self.assertCumple(nota, CONTRATO_NOTA, 'areas[].notas')
        for periodo in cuerpo['periodos']:
            self.assertCumple(periodo, CONTRATO_PERIODO, 'periodos[]')
        for cal in cuerpo['historial']:
            self.assertCumple(cal, CONTRATO_CALIFICACION, 'historial[]')

    def test_contrato_tablero(self):
        self.como('coordinacion')
        cuerpo = self.client.get('/api/tablero/?facultad=1&cohorte=2024-1').json()
        self.assertCumple(cuerpo, CONTRATO_TABLERO)
        self.assertEqual(cuerpo['filtros'], {'facultad': 1, 'programa': None, 'cohorte': '2024-1', 'periodo': None})
        self.assertCumple(cuerpo['totales'], {'estudiantes': int, 'cantidad_notas': int}, 'totales')
        for area in cuerpo['areas']:
            self.assertCumple(area, CONTRATO_AREA_TABLERO, 'areas[]')

    def test_contrato_correccion(self):
        self.como('coordinacion')
        r = self.client.patch('/api/calificaciones/1/', {'nota': '4.0', 'motivo': 'x'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertCumple(r.json(), CONTRATO_CALIFICACION)
        self.assertEqual(r.json()['nota'], '4.0')

    def test_contrato_errores(self):
        casos = [
            (None, 'get', '/api/perfil/', 401),
            ('estudiante1', 'get', '/api/tablero/', 403),
            ('estudiante1', 'get', '/api/perfil/?estudiante_id=2', 404),
            ('estudiante1', 'get', '/api/perfil/?fecha=30-11-2026', 400),
            ('coordinacion', 'get', '/api/tablero/?periodo=x', 400),
            ('coordinacion', 'patch', '/api/calificaciones/999/', 404),
        ]
        for usuario, metodo, url, codigo in casos:
            with self.subTest(url=url, usuario=usuario):
                self.client.credentials()
                if usuario:
                    self.como(usuario)
                datos = {'nota': '4.0', 'motivo': 'x'} if metodo == 'patch' else None
                r = getattr(self.client, metodo)(url, datos, format='json')
                self.assertEqual(r.status_code, codigo)
                self.assertIn('application/json', r['Content-Type'])
                self.assertIsInstance(r.json(), dict)
