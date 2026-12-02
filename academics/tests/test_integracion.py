"""Pruebas de integración: API + base inicializada con las migraciones del proyecto.

Reproducen la ficha del Proyecto 2 y el caso de integración (corregir una nota y
consultar perfil y tablero). Cada prueba corre sobre una base limpia.
"""
from datetime import timedelta

from django.core.management import call_command
from django.utils import timezone

from academics.models import Calificacion, HistorialCalificacion

from .base import CLAVE, ApiConDatosDePrueba

ALGEBRA_ANA = 1  # Álgebra Lineal, 2,0 con 2 créditos (fixture)


class PerfilFichaTests(ApiConDatosDePrueba):
    def test_perfil_destaca_programacion_y_explica_ruta_de_matematicas(self):
        self.como('estudiante1')
        r = self.client.get('/api/perfil/')
        self.assertEqual(r.status_code, 200)

        mate = self.area(r, 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 3.0)
        self.assertTrue(mate['requiere_refuerzo'])
        self.assertEqual(mate['nivel_ruta'], 1)
        self.assertEqual(mate['actividades'], ['Tutoría', 'Taller de ejercicios'])
        self.assertEqual(sorted((n['nota'], n['creditos']) for n in mate['notas_usadas']), [(2.0, 2), (3.5, 4)])
        self.assertIn('umbral de refuerzo 3,2', mate['regla'])

        prog = self.area(r, 'Programación')
        self.assertAlmostEqual(prog['promedio'], 4.2)
        self.assertTrue(prog['es_fortaleza'])

        self.assertEqual(r.json()['fortalezas'], ['Programación'])
        self.assertEqual(r.json()['areas_con_refuerzo'], ['Matemáticas'])
        self.assertEqual(r.json()['regla_aplicada']['umbral_refuerzo'], 3.2)

    def test_area_sin_notas_definitivas_deja_constancia(self):
        self.como('estudiante1')
        hum = self.area(self.client.get('/api/perfil/'), 'Humanidades')
        self.assertIsNone(hum['promedio'])
        self.assertIn('Sin calificaciones definitivas', hum['observacion'])

    def test_desempeno_por_periodo(self):
        self.como('estudiante1')
        periodos = {p['periodo']: p for p in self.client.get('/api/perfil/').json()['periodos']}
        # 2024-1: (2,0×2 + 4,0×3)/5 = 3,2 ; 2024-2: (3,5×4 + 4,5×2)/6 = 3,8333
        self.assertAlmostEqual(periodos['2024-1']['promedio'], 3.2)
        self.assertAlmostEqual(periodos['2024-2']['promedio'], 23 / 6)
        self.assertEqual(periodos['2024-2']['asignaturas_cursadas'], 3)  # incluye la pendiente

    def test_repeticion_cuenta_el_ultimo_intento_y_muestra_el_anterior(self):
        self.como('estudiante2')
        mate = self.area(self.client.get('/api/perfil/'), 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 3.8)
        self.assertEqual([n['nota'] for n in mate['intentos_anteriores']], [2.5])

    def test_ruta_nivel_2(self):
        self.como('estudiante3')
        prog = self.area(self.client.get('/api/perfil/'), 'Programación')
        self.assertEqual(prog['nivel_ruta'], 2)


class CorreccionTests(ApiConDatosDePrueba):
    def corregir(self, nota='4.0', usuario='coordinacion'):
        self.como(usuario)
        return self.client.patch(f'/api/calificaciones/{ALGEBRA_ANA}/',
                                 {'nota': nota, 'motivo': 'Error de digitación'}, format='json')

    def test_correccion_se_refleja_de_inmediato_en_perfil_y_tablero(self):
        r = self.corregir('4.0')
        self.assertEqual(r.status_code, 200)

        # Estado guardado: nota actualizada y un registro de historial.
        cal = Calificacion.objects.get(pk=ALGEBRA_ANA)
        self.assertEqual(str(cal.nota), '4.0')
        h = HistorialCalificacion.objects.get(calificacion=cal)
        self.assertEqual((str(h.nota_anterior), str(h.nota_nueva), h.usuario.username),
                         ('2.0', '4.0', 'coordinacion'))

        self.como('estudiante1')
        mate = self.area(self.client.get('/api/perfil/'), 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 22 / 6)  # 3,67
        self.assertFalse(mate['requiere_refuerzo'])
        self.assertFalse(mate['es_fortaleza'])

        self.como('coordinacion')
        tablero = self.client.get('/api/tablero/?programa=1').json()
        self.assertAlmostEqual(self.area_tablero(tablero, 'Matemáticas')['promedio'], 22 / 6)

    def test_recupera_la_recomendacion_anterior_a_la_correccion(self):
        self.corregir('4.0')
        ayer = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.como('estudiante1')
        r = self.client.get(f'/api/perfil/?fecha={ayer}')
        mate = self.area(r, 'Matemáticas')
        self.assertAlmostEqual(mate['promedio'], 3.0)
        self.assertEqual(mate['nivel_ruta'], 1)
        self.assertEqual(r.json()['regla_aplicada']['id'], 1)

    def test_correccion_de_nota_pendiente_y_reconstruccion(self):
        self.como('coordinacion')
        r = self.client.patch('/api/calificaciones/5/', {'nota': '3.9', 'motivo': 'Nota registrada'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.como('estudiante1')
        self.assertAlmostEqual(self.area(self.client.get('/api/perfil/'), 'Humanidades')['promedio'], 3.9)
        ayer = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertIsNone(self.area(self.client.get(f'/api/perfil/?fecha={ayer}'), 'Humanidades')['promedio'])

    def test_reenviar_la_misma_correccion_no_duplica_historial(self):
        self.assertEqual(self.corregir('4.0').status_code, 200)
        self.assertEqual(self.corregir('4.0').status_code, 400)
        self.assertEqual(HistorialCalificacion.objects.filter(calificacion_id=ALGEBRA_ANA).count(), 1)

    def test_estudiante_no_puede_corregir(self):
        self.assertEqual(self.corregir('5.0', usuario='estudiante1').status_code, 403)
        self.assertEqual(str(Calificacion.objects.get(pk=ALGEBRA_ANA).nota), '2.0')

    def test_nota_fuera_de_rango(self):
        self.assertEqual(self.corregir('5.5').status_code, 400)

    @staticmethod
    def area_tablero(tablero, nombre):
        return next(a for a in tablero['areas'] if a['area'] == nombre)


class PermisosTests(ApiConDatosDePrueba):
    def test_estudiante_no_ve_expediente_ajeno(self):
        self.como('estudiante2')
        self.assertEqual(self.client.get('/api/perfil/?estudiante_id=1').status_code, 404)
        self.assertEqual(self.client.get('/api/perfil/?estudiante_id=999').status_code, 404)

    def test_estudiante_ve_solo_lo_propio(self):
        self.como('estudiante2')
        r = self.client.get('/api/perfil/')
        self.assertEqual(r.json()['estudiante']['codigo'], '20241002')
        self.assertTrue(all(h['id'] in (6, 7, 8, 9) for h in r.json()['historial']))

    def test_coordinacion_puede_ver_cualquier_expediente(self):
        self.como('coordinacion')
        self.assertEqual(self.client.get('/api/perfil/?estudiante_id=1').json()['estudiante']['codigo'], '20241001')

    def test_estudiante_no_accede_al_tablero(self):
        self.como('estudiante1')
        self.assertEqual(self.client.get('/api/tablero/').status_code, 403)

    def test_sin_credenciales_o_clave_incorrecta_responde_401(self):
        self.assertEqual(self.client.get('/api/perfil/').status_code, 401)
        self.como('estudiante1', clave='incorrecta')
        self.assertEqual(self.client.get('/api/perfil/').status_code, 401)


class TableroTests(ApiConDatosDePrueba):
    """Valores esperados calculados a mano con el último intento definitivo de cada asignatura."""

    def tablero(self, consulta=''):
        self.como('coordinacion')
        r = self.client.get(f'/api/tablero/{consulta}')
        self.assertEqual(r.status_code, 200)
        return {a['area']: a for a in r.json()['areas']}, r.json()['totales']

    def assertArea(self, area, promedio, estudiantes, notas):
        if promedio is None:
            self.assertIsNone(area['promedio'])
        else:
            self.assertAlmostEqual(area['promedio'], promedio, places=4)
        self.assertEqual((area['estudiantes'], area['cantidad_notas']), (estudiantes, notas))

    def test_sin_filtros(self):
        areas, totales = self.tablero()
        self.assertArea(areas['Matemáticas'], 51.6 / 14, 3, 4)
        self.assertArea(areas['Programación'], 36.6 / 11, 3, 4)
        self.assertArea(areas['Humanidades'], None, 0, 0)
        self.assertEqual(totales, {'estudiantes': 3, 'cantidad_notas': 8})

    def test_filtro_facultad(self):
        areas, _ = self.tablero('?facultad=1')  # Ingeniería: Ana y Camila
        self.assertArea(areas['Matemáticas'], 36.4 / 10, 2, 3)
        self.assertArea(areas['Programación'], 27.6 / 8, 2, 3)
        areas, _ = self.tablero('?facultad=2')  # Ciencias y Educación: Bruno
        self.assertArea(areas['Matemáticas'], 3.8, 1, 1)
        self.assertArea(areas['Programación'], 3.0, 1, 1)

    def test_filtro_programa(self):
        areas, _ = self.tablero('?programa=1')  # Sistemas: Ana
        self.assertArea(areas['Matemáticas'], 3.0, 1, 2)
        self.assertArea(areas['Programación'], 4.2, 1, 2)
        areas, _ = self.tablero('?programa=2')  # Industrial: Camila
        self.assertArea(areas['Matemáticas'], 4.6, 1, 1)

    def test_filtro_cohorte_y_periodo(self):
        areas, totales = self.tablero('?cohorte=2024-2')
        self.assertEqual(totales['estudiantes'], 1)
        areas, _ = self.tablero('?periodo=1')  # 2024-1, sin el primer intento de Bruno
        self.assertArea(areas['Matemáticas'], 2.0, 1, 1)
        self.assertArea(areas['Programación'], 3.5, 2, 2)

    def test_filtro_sin_resultados(self):
        areas, totales = self.tablero('?facultad=999')
        self.assertEqual(totales, {'estudiantes': 0, 'cantidad_notas': 0})
        self.assertTrue(all(a['promedio'] is None for a in areas.values()))

    def test_filtro_invalido(self):
        self.como('coordinacion')
        self.assertEqual(self.client.get('/api/tablero/?facultad=abc').status_code, 400)


class CargaRepetibleTests(ApiConDatosDePrueba):
    def test_recargar_datos_deja_el_mismo_resultado(self):
        self.como('estudiante1')
        antes = self.client.get('/api/perfil/').json()['areas']
        call_command('cargar_datos_prueba', password=CLAVE, verbosity=0)
        self.assertEqual(self.client.get('/api/perfil/').json()['areas'], antes)
