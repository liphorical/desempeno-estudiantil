"""Pruebas unitarias de las reglas de negocio (sin base de datos).

Cada caso se puede comprobar a mano.
"""
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from academics.services import (
    MENSAJE_SIN_NOTAS,
    Registro,
    evaluar_area,
    formatear,
    promedio_ponderado,
    ultimos_intentos_definitivos,
)

REGLA = SimpleNamespace(umbral_refuerzo=Decimal('3.2'), umbral_fortaleza=Decimal('4.0'),
                        umbral_nivel2=Decimal('2.5'))
D = Decimal


class PromedioPonderadoTests(SimpleTestCase):
    def test_caso_ficha_matematicas(self):
        # (2,0 × 2 + 3,5 × 4) / 6 = 18 / 6 = 3,0
        self.assertEqual(promedio_ponderado([(D('2.0'), 2), (D('3.5'), 4)]), D('3.0'))

    def test_caso_ficha_programacion(self):
        # (4,0 × 3 + 4,5 × 2) / 5 = 21 / 5 = 4,2
        self.assertEqual(promedio_ponderado([(D('4.0'), 3), (D('4.5'), 2)]), D('4.2'))

    def test_correccion_del_adr(self):
        # (4,0 × 2 + 3,5 × 4) / 6 = 22 / 6 = 3,666...
        self.assertAlmostEqual(float(promedio_ponderado([(D('4.0'), 2), (D('3.5'), 4)])), 3.6667, places=4)

    def test_sin_notas_devuelve_none(self):
        self.assertIsNone(promedio_ponderado([]))

    def test_una_sola_nota(self):
        self.assertEqual(promedio_ponderado([(D('0.0'), 3)]), D('0'))


class ReglaRefuerzoTests(SimpleTestCase):
    def test_promedio_inferior_a_3_2_requiere_refuerzo_nivel_1(self):
        r = evaluar_area(D('3.0'), REGLA)
        self.assertTrue(r['requiere_refuerzo'])
        self.assertEqual(r['nivel_ruta'], 1)
        self.assertEqual(r['actividades'], ['Tutoría', 'Taller de ejercicios'])
        self.assertIn('RN-05', r['regla'])
        self.assertIn('el promedio 3,00 es menor que el umbral de refuerzo 3,2', r['regla'])

    def test_promedio_igual_a_3_2_no_requiere_refuerzo(self):
        r = evaluar_area(D('3.2'), REGLA)
        self.assertFalse(r['requiere_refuerzo'])
        self.assertIsNone(r['nivel_ruta'])
        self.assertEqual(r['actividades'], [])

    def test_promedio_superior_a_3_2_no_requiere_refuerzo(self):
        r = evaluar_area(D('3.21'), REGLA)
        self.assertFalse(r['requiere_refuerzo'])
        self.assertFalse(r['es_fortaleza'])

    def test_redondeo_no_afecta_la_comparacion(self):
        # RN-06: 3,195 se muestra como 3,20 pero sí requiere refuerzo.
        r = evaluar_area(D('3.195'), REGLA)
        self.assertTrue(r['requiere_refuerzo'])
        self.assertEqual(f"{D('3.195'):.2f}", '3.20')
        self.assertIn('3,195', r['regla'])

    def test_promedio_menor_a_2_5_es_nivel_2(self):
        r = evaluar_area(D('2.2'), REGLA)
        self.assertEqual(r['nivel_ruta'], 2)
        self.assertEqual(r['actividades'], ['Curso nivelatorio', 'Tutoría', 'Taller de ejercicios'])

    def test_promedio_igual_a_2_5_es_nivel_1(self):
        self.assertEqual(evaluar_area(D('2.5'), REGLA)['nivel_ruta'], 1)

    def test_promedio_4_0_es_fortaleza(self):
        r = evaluar_area(D('4.0'), REGLA)
        self.assertTrue(r['es_fortaleza'])
        self.assertIn('RN-07', r['regla'])

    def test_promedio_4_2_es_fortaleza(self):
        self.assertTrue(evaluar_area(D('4.2'), REGLA)['es_fortaleza'])

    def test_area_sin_notas_deja_constancia(self):
        r = evaluar_area(None, REGLA)
        self.assertFalse(r['requiere_refuerzo'])
        self.assertEqual(r['regla'], MENSAJE_SIN_NOTAS)


class UltimoIntentoTests(SimpleTestCase):
    @staticmethod
    def reg(asignatura, intento, nota, estado='DEFINITIVA', pk=None):
        cal = SimpleNamespace(id=pk or (asignatura * 10 + intento), asignatura_id=asignatura, intento=intento)
        return Registro(cal, None if nota is None else D(nota), estado)

    def test_cuenta_solo_el_ultimo_intento(self):
        vigentes = ultimos_intentos_definitivos([self.reg(1, 1, '2.5'), self.reg(1, 2, '3.8')])
        self.assertEqual([r.nota for r in vigentes], [D('3.8')])

    def test_excluye_retiros_y_pendientes(self):
        vigentes = ultimos_intentos_definitivos([
            self.reg(1, 1, '3.0'), self.reg(2, 1, None, 'RETIRADA'), self.reg(3, 1, None, 'PENDIENTE'),
        ])
        self.assertEqual([r.cal.asignatura_id for r in vigentes], [1])

    def test_intento_pendiente_no_reemplaza_al_definitivo(self):
        vigentes = ultimos_intentos_definitivos([self.reg(1, 1, '2.0'), self.reg(1, 2, None, 'PENDIENTE')])
        self.assertEqual([r.nota for r in vigentes], [D('2.0')])


class FormatoTests(SimpleTestCase):
    def test_formato(self):
        self.assertEqual(formatear(D('3.0')), '3,00')
        self.assertEqual(formatear(D('3.195')), '3,195')
