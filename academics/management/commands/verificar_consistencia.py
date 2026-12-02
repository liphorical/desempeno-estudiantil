"""Comprobación funcional después de cada ensayo de carga (ADR-001, sección 7).

1. Promedios: para cada estudiante, el perfil que entrega la aplicación
   (services.calcular_perfil) coincide con un cálculo independiente en SQL
   sobre las notas guardadas (último intento definitivo, ponderado por créditos).
2. Historial: en cada calificación corregida, la última anotación del historial
   coincide con la nota guardada (la corrección y su auditoría quedaron juntas).
3. Correcciones: el número de anotaciones del historial es igual al número de
   correcciones que el generador de carga recibió como exitosas (--correcciones).
4. Tablero: los totales sin filtros coinciden con el conteo en SQL.

El aislamiento de datos (cada usuario recibe solo lo suyo) lo comprueba k6 en
cada respuesta durante el ensayo (métrica fugas_de_datos).
Termina con código 1 si alguna comprobación falla.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from academics.models import Area, Calificacion, Estudiante, HistorialCalificacion
from academics.services import calcular_perfil, calcular_tablero

SQL_PROMEDIOS = """
WITH ultimo AS (
    SELECT c.estudiante_id, c.asignatura_id, c.nota,
           ROW_NUMBER() OVER (PARTITION BY c.estudiante_id, c.asignatura_id ORDER BY c.intento DESC) AS orden
    FROM academics_calificacion c
    WHERE c.estado = 'DEFINITIVA' AND c.nota IS NOT NULL
)
SELECT u.estudiante_id, a.area_id, SUM(u.nota * a.creditos) * 1.0 / SUM(a.creditos), COUNT(*)
FROM ultimo u JOIN academics_asignatura a ON a.id = u.asignatura_id
WHERE u.orden = 1 AND a.area_id IS NOT NULL
GROUP BY u.estudiante_id, a.area_id
"""
TOLERANCIA = 1e-6


class Command(BaseCommand):
    help = 'Verifica promedios, historial y totales después de una prueba de carga.'

    def add_arguments(self, parser):
        parser.add_argument('--correcciones', type=int, default=None,
                            help='Correcciones exitosas (HTTP 200) que reportó el generador de carga.')

    def handle(self, *args, **opciones):
        resultado = {}
        fallas = []

        # 1. Promedios del perfil frente a SQL independiente
        with connection.cursor() as cursor:
            cursor.execute(SQL_PROMEDIOS)
            esperado = {(e, a): (float(p), n) for e, a, p, n in cursor.fetchall()}
        nombres_area = dict(Area.objects.values_list('id', 'nombre'))
        diferencias = 0
        revisados = 0
        for estudiante in Estudiante.objects.select_related('user'):
            for area in calcular_perfil(estudiante)['areas']:
                if area['promedio'] is None:
                    continue
                revisados += 1
                area_id = next(i for i, n in nombres_area.items() if n == area['area'])
                promedio_sql, notas_sql = esperado.get((estudiante.id, area_id), (None, 0))
                if (promedio_sql is None or abs(area['promedio'] - promedio_sql) > TOLERANCIA
                        or area['cantidad_notas'] != notas_sql):
                    diferencias += 1
                    if diferencias <= 5:
                        fallas.append(f'Promedio distinto: estudiante {estudiante.codigo}, {area["area"]}: '
                                      f'aplicación {area["promedio"]} ({area["cantidad_notas"]} notas), '
                                      f'SQL {promedio_sql} ({notas_sql} notas)')
        faltantes = len(esperado) - revisados
        if faltantes:
            fallas.append(f'{faltantes} promedios de SQL no aparecen en ningún perfil')
        resultado['promedios_revisados'] = revisados
        resultado['promedios_distintos'] = diferencias

        # 2. Historial coherente con la nota guardada
        incoherentes = 0
        corregidas = Calificacion.objects.filter(historial__isnull=False).distinct().prefetch_related('historial')
        for cal in corregidas:
            ultima = max(cal.historial.all(), key=lambda h: (h.fecha, h.id))
            if ultima.nota_nueva != cal.nota or cal.estado != 'DEFINITIVA':
                incoherentes += 1
        if incoherentes:
            fallas.append(f'{incoherentes} calificaciones cuya nota no coincide con su última corrección')
        resultado['calificaciones_corregidas'] = corregidas.count()
        resultado['historial_incoherente'] = incoherentes

        # 3. Una anotación por cada corrección exitosa
        anotaciones = HistorialCalificacion.objects.count()
        resultado['anotaciones_historial'] = anotaciones
        if opciones['correcciones'] is not None:
            resultado['correcciones_reportadas'] = opciones['correcciones']
            if anotaciones != opciones['correcciones']:
                fallas.append(f'Historial con {anotaciones} anotaciones, pero el generador recibió '
                              f'{opciones["correcciones"]} correcciones exitosas')

        # 4. Totales del tablero
        totales = calcular_tablero()['totales']
        notas_sql = sum(n for _, n in esperado.values())
        estudiantes_sql = len({e for e, _ in esperado})
        resultado['tablero'] = totales
        if totales != {'estudiantes': estudiantes_sql, 'cantidad_notas': notas_sql}:
            fallas.append(f'Tablero {totales} distinto de SQL '
                          f'(estudiantes {estudiantes_sql}, notas {notas_sql})')

        resultado['fallas'] = fallas
        resultado['ok'] = not fallas
        for linea in fallas:
            self.stderr.write(f'FALLA: {linea}')
        self.stdout.write(json.dumps(resultado, ensure_ascii=False))
        if fallas:
            raise CommandError('La comprobación funcional falló.')
        self.stdout.write(self.style.SUCCESS(
            f'Comprobación funcional correcta: {revisados} promedios, {anotaciones} correcciones auditadas.'))
