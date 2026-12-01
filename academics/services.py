from decimal import Decimal
from django.db.models import Q, Max
from .models import Calificacion, VersionRegla, Asignatura, Area

def get_regla_vigente(fecha=None):
    from django.utils import timezone
    if fecha is None:
        fecha = timezone.now()
    return VersionRegla.objects.filter(vigente_desde__lte=fecha).order_by('-vigente_desde').first()

def calcular_promedio_ponderado(calificaciones):
    """Calcula promedio ponderado por créditos. Solo notas DEFINITIVA."""
    total_ponderado = Decimal('0')
    total_creditos = Decimal('0')
    for cal in calificaciones:
        if cal.estado == 'DEFINITIVA' and cal.nota is not None:
            total_ponderado += cal.nota * cal.asignatura.creditos
            total_creditos += cal.asignatura.creditos
    if total_creditos == 0:
        return None
    return total_ponderado / total_creditos

def obtener_calificaciones_definitivas(estudiante, fecha=None):
    """Obtiene la última nota definitiva por asignatura (RN-02)."""
    # Último intento por asignatura
    subquery = Calificacion.objects.filter(
        estudiante=estudiante,
        estado='DEFINITIVA'
    ).values('asignatura').annotate(max_intento=Max('intento'))

    q = Q()
    for item in subquery:
        q |= Q(asignatura_id=item['asignatura'], intento=item['max_intento'])

    qs = Calificacion.objects.filter(
        estudiante=estudiante,
        estado='DEFINITIVA'
    ).filter(q).select_related('asignatura', 'asignatura__area', 'periodo')

    if fecha:
        qs = qs.filter(updated_at__lte=fecha)  # simplificado; en producción usar historial
    return qs

def calcular_perfil_por_areas(estudiante, fecha=None):
    regla = get_regla_vigente(fecha)
    if not regla:
        regla = VersionRegla(umbral_refuerzo=Decimal('3.2'), umbral_fortaleza=Decimal('4.0'), umbral_nivel2=Decimal('2.5'))

    calificaciones = obtener_calificaciones_definitivas(estudiante, fecha)
    areas = {}

    for cal in calificaciones:
        area_nombre = cal.asignatura.area.nombre if cal.asignatura.area else 'Sin área'
        if area_nombre not in areas:
            areas[area_nombre] = {'calificaciones': [], 'creditos': 0, 'ponderado': Decimal('0')}
        areas[area_nombre]['calificaciones'].append(cal)
        areas[area_nombre]['ponderado'] += cal.nota * cal.asignatura.creditos
        areas[area_nombre]['creditos'] += cal.asignatura.creditos

    resultado = []
    for nombre, data in areas.items():
        promedio = (data['ponderado'] / data['creditos']) if data['creditos'] > 0 else None
        requiere_refuerzo = False
        es_fortaleza = False
        nivel = None
        actividades = []

        if promedio is not None:
            if promedio < regla.umbral_refuerzo:
                requiere_refuerzo = True
                if promedio < regla.umbral_nivel2:
                    nivel = 2
                    actividades = ['Curso nivelatorio', 'Tutoría', 'Taller de ejercicios']
                else:
                    nivel = 1
                    actividades = ['Tutoría', 'Taller de ejercicios']
            if promedio >= regla.umbral_fortaleza:
                es_fortaleza = True

        resultado.append({
            'area': nombre,
            'promedio': float(promedio) if promedio is not None else None,
            'creditos': data['creditos'],
            'requiere_refuerzo': requiere_refuerzo,
            'es_fortaleza': es_fortaleza,
            'nivel_ruta': nivel,
            'actividades': actividades,
            'notas_usadas': [
                {'asignatura': c.asignatura.nombre, 'nota': float(c.nota), 'creditos': c.asignatura.creditos}
                for c in data['calificaciones']
            ]
        })

    return {
        'regla_aplicada': {
            'umbral_refuerzo': float(regla.umbral_refuerzo),
            'umbral_fortaleza': float(regla.umbral_fortaleza),
            'vigente_desde': regla.vigente_desde.isoformat() if hasattr(regla, 'vigente_desde') and regla.vigente_desde else None
        },
        'areas': resultado
    }
