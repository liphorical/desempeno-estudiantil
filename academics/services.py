"""Reglas de negocio del perfil académico y del tablero (ADR-001, sección 2.3).

Las funciones puras (promedio_ponderado, evaluar_area, ultimos_intentos_definitivos)
no tocan la base de datos y se prueban de forma unitaria.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Area, Calificacion, HistorialCalificacion, VersionRegla
from .observabilidad import CORRECCIONES

logger = logging.getLogger(__name__)

DEFINITIVA = 'DEFINITIVA'
SIN_AREA = 'Sin área'
MENSAJE_SIN_NOTAS = 'Sin calificaciones definitivas suficientes para evaluar el área'
ACTIVIDADES = {
    1: ['Tutoría', 'Taller de ejercicios'],
    2: ['Curso nivelatorio', 'Tutoría', 'Taller de ejercicios'],
}


# ---------------------------------------------------------------------------
# Funciones puras
# ---------------------------------------------------------------------------

def formatear(valor):
    """Muestra 2 decimales con coma, o 3 si el tercero no es cero (p. ej. 3,195; RN-06)."""
    texto = f"{valor:.3f}"
    return (texto[:-1] if texto.endswith('0') else texto).replace('.', ',')


def _umbral(valor):
    """Umbral con coma decimal y sin ceros sobrantes: 3,2 · 4,0 · 2,5."""
    return f"{Decimal(valor):.1f}".replace('.', ',')


def promedio_ponderado(pares):
    """RN-01: suma(nota × créditos) / suma(créditos). `pares` = [(nota, creditos)].

    Devuelve None si no hay créditos (área sin notas definitivas).
    """
    total = sum((Decimal(nota) * creditos for nota, creditos in pares), Decimal('0'))
    creditos = sum(c for _, c in pares)
    return total / creditos if creditos else None


def evaluar_area(promedio, regla):
    """RN-05 a RN-08: refuerzo, nivel de ruta, actividades y fortaleza.

    La comparación usa el promedio sin redondear (RN-06).
    """
    if promedio is None:
        return {
            'requiere_refuerzo': False, 'es_fortaleza': False, 'nivel_ruta': None,
            'actividades': [], 'regla': MENSAJE_SIN_NOTAS,
        }

    requiere_refuerzo = promedio < regla.umbral_refuerzo
    es_fortaleza = promedio >= regla.umbral_fortaleza
    nivel = None
    p = formatear(promedio)
    if requiere_refuerzo and promedio < regla.umbral_nivel2:
        nivel = 2
        explicacion = (f"RN-08 nivel 2: el promedio {p} es menor que {_umbral(regla.umbral_nivel2)}; "
                       f"se recomienda curso nivelatorio, tutoría y taller.")
    elif requiere_refuerzo:
        nivel = 1
        explicacion = (f"RN-05 y RN-08 nivel 1: el promedio {p} es menor que el umbral de refuerzo "
                       f"{_umbral(regla.umbral_refuerzo)} y no es menor que {_umbral(regla.umbral_nivel2)}; "
                       f"se recomienda tutoría y taller.")
    elif es_fortaleza:
        explicacion = (f"RN-07: el promedio {p} es mayor o igual que {_umbral(regla.umbral_fortaleza)}; "
                       f"el área es fortaleza.")
    else:
        explicacion = (f"El promedio {p} está entre el umbral de refuerzo {_umbral(regla.umbral_refuerzo)} "
                       f"y el de fortaleza {_umbral(regla.umbral_fortaleza)}; no requiere refuerzo.")

    return {
        'requiere_refuerzo': requiere_refuerzo,
        'es_fortaleza': es_fortaleza,
        'nivel_ruta': nivel,
        'actividades': list(ACTIVIDADES.get(nivel, [])),
        'regla': explicacion,
    }


@dataclass
class Registro:
    """Una calificación tal como estaba en el momento consultado."""
    cal: Calificacion
    nota: Decimal | None
    estado: str

    @property
    def cuenta(self):
        return self.estado == DEFINITIVA and self.nota is not None


def ultimos_intentos_definitivos(registros):
    """RN-02: por asignatura, solo cuenta la nota definitiva del intento más alto."""
    mejores = {}
    for r in registros:
        if not r.cuenta:
            continue
        actual = mejores.get(r.cal.asignatura_id)
        if actual is None or r.cal.intento > actual.cal.intento:
            mejores[r.cal.asignatura_id] = r
    return list(mejores.values())


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------

def regla_por_defecto():
    return VersionRegla(umbral_refuerzo=Decimal('3.2'), umbral_fortaleza=Decimal('4.0'),
                        umbral_nivel2=Decimal('2.5'), descripcion='Reglas por defecto')


def get_regla_vigente(momento=None):
    """RN-10: la versión activa es la última con vigente_desde <= momento."""
    momento = momento or timezone.now()
    regla = VersionRegla.objects.filter(vigente_desde__lte=momento).order_by('-vigente_desde').first()
    return regla or regla_por_defecto()


def fin_del_dia(fecha):
    """Convierte una fecha en el último instante de ese día (hora de Bogotá)."""
    return timezone.make_aware(datetime.combine(fecha, time.max), timezone.get_current_timezone())


def calificaciones_en(estudiante, momento=None):
    """Reconstruye las calificaciones del estudiante en `momento` (ADR 4.3).

    Si una calificación se corrigió después de `momento`, se usa la nota y el
    estado anteriores a la primera corrección posterior.
    """
    qs = (estudiante.calificaciones
          .select_related('asignatura__area', 'periodo')
          .prefetch_related('historial'))
    if momento is not None:
        qs = qs.filter(created_at__lte=momento)

    registros = []
    for cal in qs:
        nota, estado = cal.nota, cal.estado
        if momento is not None:
            posteriores = sorted((h for h in cal.historial.all() if h.fecha > momento),
                                 key=lambda h: (h.fecha, h.id))
            if posteriores:
                primera = posteriores[0]
                nota = primera.nota_anterior
                estado = primera.estado_anterior or estado
        registros.append(Registro(cal, nota, estado))
    return registros


def _nombre_area(registro):
    area = registro.cal.asignatura.area
    return area.nombre if area else SIN_AREA


def _nota_json(r):
    return {
        'calificacion_id': r.cal.id,
        'asignatura': r.cal.asignatura.nombre,
        'periodo': r.cal.periodo.nombre,
        'nota': float(r.nota),
        'creditos': r.cal.asignatura.creditos,
        'intento': r.cal.intento,
    }


def calcular_perfil(estudiante, momento=None):
    regla = get_regla_vigente(momento)
    registros = calificaciones_en(estudiante, momento)
    vigentes = ultimos_intentos_definitivos(registros)
    ids_vigentes = {r.cal.id for r in vigentes}

    # Todas las áreas cursadas aparecen, aunque no tengan notas definitivas (RN-04).
    por_area = {_nombre_area(r): [] for r in registros}
    anteriores = {nombre: [] for nombre in por_area}
    for r in registros:
        if r.cal.id in ids_vigentes:
            por_area[_nombre_area(r)].append(r)
        elif r.cuenta:
            anteriores[_nombre_area(r)].append(r)

    areas = []
    for nombre in sorted(por_area):
        usadas = sorted(por_area[nombre], key=lambda r: (r.cal.periodo.fecha_inicio, r.cal.asignatura.codigo))
        promedio = promedio_ponderado([(r.nota, r.cal.asignatura.creditos) for r in usadas])
        areas.append({
            'area': nombre,
            'promedio': float(promedio) if promedio is not None else None,
            'promedio_mostrado': f"{promedio:.2f}" if promedio is not None else None,
            'creditos': sum(r.cal.asignatura.creditos for r in usadas),
            'cantidad_notas': len(usadas),
            **evaluar_area(promedio, regla),
            'notas_usadas': [_nota_json(r) for r in usadas],
            'intentos_anteriores': [_nota_json(r) for r in anteriores[nombre]],
            'observacion': MENSAJE_SIN_NOTAS if promedio is None else None,
        })

    # Desempeño por periodo: notas definitivas obtenidas en cada periodo.
    periodos = {}
    for r in registros:
        periodos.setdefault(r.cal.periodo, []).append(r)
    desempeno = []
    for periodo in sorted(periodos, key=lambda p: p.fecha_inicio):
        definitivas = [r for r in periodos[periodo] if r.cuenta]
        promedio = promedio_ponderado([(r.nota, r.cal.asignatura.creditos) for r in definitivas])
        desempeno.append({
            'periodo': periodo.nombre,
            'promedio': float(promedio) if promedio is not None else None,
            'promedio_mostrado': f"{promedio:.2f}" if promedio is not None else None,
            'creditos': sum(r.cal.asignatura.creditos for r in definitivas),
            'cantidad_notas': len(definitivas),
            'asignaturas_cursadas': len(periodos[periodo]),
        })

    return {
        'fecha_consulta': momento.isoformat() if momento else None,
        'regla_aplicada': {
            'id': regla.pk,
            'descripcion': regla.descripcion,
            'umbral_refuerzo': float(regla.umbral_refuerzo),
            'umbral_fortaleza': float(regla.umbral_fortaleza),
            'umbral_nivel2': float(regla.umbral_nivel2),
            'vigente_desde': regla.vigente_desde.isoformat() if regla.vigente_desde else None,
        },
        'fortalezas': [a['area'] for a in areas if a['es_fortaleza']],
        'areas_con_refuerzo': [a['area'] for a in areas if a['requiere_refuerzo']],
        'areas': areas,
        'periodos': desempeno,
    }


def calificaciones_vigentes():
    """Versión SQL de RN-02 para el tablero: último intento definitivo por estudiante y asignatura."""
    ultimo = (Calificacion.objects
              .filter(estudiante=OuterRef('estudiante'), asignatura=OuterRef('asignatura'),
                      estado=DEFINITIVA, nota__isnull=False)
              .order_by('-intento')
              .values('intento')[:1])
    return Calificacion.objects.filter(estado=DEFINITIVA, nota__isnull=False, intento=Subquery(ultimo))


def calcular_tablero(facultad=None, programa=None, cohorte=None, periodo=None):
    """RN-09: promedio ponderado por área del grupo filtrado, con estudiantes y notas que lo sustentan."""
    qs = calificaciones_vigentes()
    if facultad is not None:
        qs = qs.filter(estudiante__programa__facultad_id=facultad)
    if programa is not None:
        qs = qs.filter(estudiante__programa_id=programa)
    if cohorte:
        qs = qs.filter(estudiante__cohorte=cohorte)
    if periodo is not None:
        qs = qs.filter(periodo_id=periodo)

    ponderado = ExpressionWrapper(F('nota') * F('asignatura__creditos'),
                                  output_field=DecimalField(max_digits=12, decimal_places=2))
    filas = (qs.values('asignatura__area_id')
             .annotate(suma=Sum(ponderado), creditos=Sum('asignatura__creditos'),
                       notas=Count('id'), estudiantes=Count('estudiante', distinct=True)))
    por_area = {f['asignatura__area_id']: f for f in filas}

    areas = []
    for area in Area.objects.order_by('nombre'):
        fila = por_area.get(area.id)
        promedio = Decimal(str(fila['suma'])) / fila['creditos'] if fila and fila['creditos'] else None
        areas.append({
            'area': area.nombre,
            'promedio': float(promedio) if promedio is not None else None,
            'promedio_mostrado': f"{promedio:.2f}" if promedio is not None else None,
            'estudiantes': fila['estudiantes'] if fila else 0,
            'cantidad_notas': fila['notas'] if fila else 0,
        })

    totales = qs.aggregate(estudiantes=Count('estudiante', distinct=True), cantidad_notas=Count('id'))
    return {
        'filtros': {'facultad': facultad, 'programa': programa, 'cohorte': cohorte, 'periodo': periodo},
        'totales': totales,
        'areas': areas,
    }


class NotaSinCambios(Exception):
    """La calificación ya es definitiva con ese valor; no se registra otra corrección."""


def corregir_nota(calificacion_id, nota, motivo, usuario):
    """Corrige una nota y registra el historial en la misma transacción (ADR 4.3)."""
    with transaction.atomic():
        # El bloqueo evita que dos correcciones simultáneas lean la misma nota anterior.
        calificacion = get_object_or_404(Calificacion.objects.select_for_update(), pk=calificacion_id)
        if calificacion.nota == nota and calificacion.estado == DEFINITIVA:
            CORRECCIONES.labels('sin_cambio').inc()
            raise NotaSinCambios()

        HistorialCalificacion.objects.create(
            calificacion=calificacion,
            nota_anterior=calificacion.nota,
            estado_anterior=calificacion.estado,
            nota_nueva=nota,
            motivo=motivo,
            usuario=usuario,
        )
        calificacion.nota = nota
        calificacion.estado = DEFINITIVA
        calificacion.save()
    CORRECCIONES.labels('aplicada').inc()
    # Sin valores de notas en el registro: son datos académicos personales.
    logger.info('corrección registrada', extra={
        'calificacion_id': calificacion.id, 'estudiante_id': calificacion.estudiante_id,
        'corregido_por': getattr(usuario, 'username', None)})
    return calificacion
