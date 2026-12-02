"""Pruebas de contrato: las respuestas reales de la API cumplen docs/openapi.yaml.

1. El archivo publicado docs/openapi.yaml coincide con el esquema que genera el
   código (si alguien cambia la API sin regenerarlo, la prueba falla).
2. Cada respuesta (200 y errores) se valida contra el esquema de su operación y
   código de estado: tipos, campos obligatorios, nulos, enums, patrones y
   límites. Además se rechazan campos que el contrato no declara.
"""
import re
import tempfile
from pathlib import Path

import yaml
from django.conf import settings
from django.core.management import call_command

from .base import ApiConDatosDePrueba

RUTA_CONTRATO = Path(settings.BASE_DIR) / 'docs' / 'openapi.yaml'
TIPOS = {
    'object': dict, 'array': list, 'string': str, 'boolean': bool,
    'integer': int, 'number': (int, float),
}


def cargar_contrato():
    return yaml.safe_load(RUTA_CONTRATO.read_text(encoding='utf-8'))


class Validador:
    """Validador mínimo del subconjunto de OpenAPI 3.0 que genera drf-spectacular."""

    def __init__(self, contrato):
        self.contrato = contrato

    def resolver(self, esquema):
        while '$ref' in esquema:
            nodo = self.contrato
            for parte in esquema['$ref'].lstrip('#/').split('/'):
                nodo = nodo[parte]
            esquema = nodo
        return esquema

    def errores(self, valor, esquema, ruta='respuesta'):
        esquema = self.resolver(esquema)
        if valor is None:
            return [] if esquema.get('nullable') else [f'{ruta}: es null y el contrato no lo permite']

        errores = []
        tipo = esquema.get('type')
        if tipo:
            esperado = TIPOS[tipo]
            if not isinstance(valor, esperado) or (tipo in ('integer', 'number') and isinstance(valor, bool)):
                return [f'{ruta}: se esperaba {tipo}, llegó {type(valor).__name__} ({valor!r})']
        if 'enum' in esquema and valor not in esquema['enum']:
            errores.append(f'{ruta}: {valor!r} no está en {esquema["enum"]}')
        if 'pattern' in esquema and not re.search(esquema['pattern'], valor):
            errores.append(f'{ruta}: {valor!r} no cumple el patrón {esquema["pattern"]}')
        if 'minimum' in esquema and valor < esquema['minimum']:
            errores.append(f'{ruta}: {valor} es menor que {esquema["minimum"]}')
        if 'maximum' in esquema and valor > esquema['maximum']:
            errores.append(f'{ruta}: {valor} es mayor que {esquema["maximum"]}')

        if tipo == 'object' and 'properties' in esquema:
            propiedades = esquema['properties']
            for campo in esquema.get('required', []):
                if campo not in valor:
                    errores.append(f'{ruta}.{campo}: falta (es obligatorio)')
            for campo in valor:
                if campo not in propiedades:
                    errores.append(f'{ruta}.{campo}: el contrato no declara este campo')
            for campo, sub in propiedades.items():
                if campo in valor:
                    errores += self.errores(valor[campo], sub, f'{ruta}.{campo}')
        if tipo == 'array':
            for i, elemento in enumerate(valor):
                errores += self.errores(elemento, esquema['items'], f'{ruta}[{i}]')
        return errores


class ContratoPublicadoTests(ApiConDatosDePrueba):
    def test_docs_openapi_coincide_con_el_codigo(self):
        with tempfile.TemporaryDirectory() as carpeta:
            generado = Path(carpeta) / 'openapi.yaml'
            call_command('spectacular', file=str(generado), validate=True, fail_on_warn=True)
            self.assertEqual(
                cargar_contrato(), yaml.safe_load(generado.read_text(encoding='utf-8')),
                'docs/openapi.yaml está desactualizado: ejecute '
                '"DJANGO_DEBUG=True python manage.py spectacular --file docs/openapi.yaml --validate --fail-on-warn"',
            )

    def test_el_contrato_declara_las_tres_operaciones(self):
        rutas = cargar_contrato()['paths']
        self.assertEqual(set(rutas), {'/api/perfil/', '/api/tablero/', '/api/calificaciones/{id}/'})
        self.assertIn('get', rutas['/api/perfil/'])
        self.assertIn('get', rutas['/api/tablero/'])
        self.assertIn('patch', rutas['/api/calificaciones/{id}/'])


class RespuestasCumplenContratoTests(ApiConDatosDePrueba):
    @classmethod
    def setUpClass(cls):
        # Se lee antes de abrir la transacción de la clase: si el archivo falta,
        # falla esta clase sin dejar la conexión en mal estado para las demás.
        cls.contrato = cargar_contrato()
        cls.validador = Validador(cls.contrato)
        super().setUpClass()

    def assertCumple(self, respuesta, ruta, metodo):
        codigo = str(respuesta.status_code)
        operacion = self.contrato['paths'][ruta][metodo]
        self.assertIn(codigo, operacion['responses'], f'{metodo.upper()} {ruta}: el contrato no declara {codigo}')
        self.assertIn('application/json', respuesta['Content-Type'])
        esquema = operacion['responses'][codigo]['content']['application/json']['schema']
        errores = self.validador.errores(respuesta.json(), esquema)
        self.assertEqual(errores, [], f'{metodo.upper()} {ruta} {codigo} no cumple el contrato')

    def test_perfil_de_cada_estudiante(self):
        for usuario in ('estudiante1', 'estudiante2', 'estudiante3'):
            with self.subTest(usuario=usuario):
                self.como(usuario)
                r = self.client.get('/api/perfil/')
                self.assertEqual(r.status_code, 200)
                self.assertCumple(r, '/api/perfil/', 'get')

    def test_perfil_en_fecha_y_de_coordinacion(self):
        self.como('estudiante1')
        self.assertCumple(self.client.get('/api/perfil/?fecha=2025-01-01'), '/api/perfil/', 'get')
        self.como('coordinacion')
        self.assertCumple(self.client.get('/api/perfil/?estudiante_id=2'), '/api/perfil/', 'get')

    def test_tablero_con_y_sin_filtros(self):
        self.como('coordinacion')
        for consulta in ('', '?facultad=1', '?programa=2&cohorte=2024-2', '?periodo=1', '?facultad=999'):
            with self.subTest(consulta=consulta):
                r = self.client.get(f'/api/tablero/{consulta}')
                self.assertEqual(r.status_code, 200)
                self.assertCumple(r, '/api/tablero/', 'get')

    def test_correccion(self):
        self.como('coordinacion')
        r = self.client.patch('/api/calificaciones/1/', {'nota': '4.0', 'motivo': 'x'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertCumple(r, '/api/calificaciones/{id}/', 'patch')

    def test_errores_declarados(self):
        casos = [
            (None, 'get', '/api/perfil/', '/api/perfil/', 401),
            ('estudiante1', 'get', '/api/perfil/?estudiante_id=2', '/api/perfil/', 404),
            ('estudiante1', 'get', '/api/perfil/?fecha=30-11-2026', '/api/perfil/', 400),
            ('estudiante1', 'get', '/api/tablero/', '/api/tablero/', 403),
            ('coordinacion', 'get', '/api/tablero/?periodo=x', '/api/tablero/', 400),
            ('estudiante1', 'patch', '/api/calificaciones/1/', '/api/calificaciones/{id}/', 403),
            ('coordinacion', 'patch', '/api/calificaciones/999/', '/api/calificaciones/{id}/', 404),
        ]
        for usuario, metodo, url, ruta, codigo in casos:
            with self.subTest(url=url, usuario=usuario):
                self.client.credentials()
                if usuario:
                    self.como(usuario)
                datos = {'nota': '4.0', 'motivo': 'x'} if metodo == 'patch' else None
                r = getattr(self.client, metodo)(url, datos, format='json')
                self.assertEqual(r.status_code, codigo)
                self.assertCumple(r, ruta, metodo)


class ValidadorTests(ApiConDatosDePrueba):
    """El validador detecta violaciones (si no, las pruebas anteriores no valdrían nada)."""

    def test_detecta_campo_faltante_extra_y_tipo(self):
        v = Validador(cargar_contrato())
        esquema = {'$ref': '#/components/schemas/TotalesTablero'}
        self.assertEqual(v.errores({'estudiantes': 1, 'cantidad_notas': 2}, esquema), [])
        self.assertTrue(v.errores({'estudiantes': 1}, esquema))                                   # falta
        self.assertTrue(v.errores({'estudiantes': 1, 'cantidad_notas': 2, 'x': 0}, esquema))      # sobra
        self.assertTrue(v.errores({'estudiantes': '1', 'cantidad_notas': 2}, esquema))            # tipo
        self.assertTrue(v.errores({'estudiantes': None, 'cantidad_notas': 2}, esquema))           # null
        self.assertTrue(v.errores('PENDIENTEX', {'$ref': '#/components/schemas/EstadoEnum'}))     # enum
