"""API REST (JSON). La interfaz web está en views_web.py y usa las mismas reglas."""
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Calificacion
from .permisos import estudiante_visible
from .serializers import CalificacionSerializer, CorreccionCalificacionSerializer
from .services import NotaSinCambios, calcular_perfil, calcular_tablero, corregir_nota, fin_del_dia


def _entero(request, nombre):
    valor = request.query_params.get(nombre)
    if valor in (None, ''):
        return None
    try:
        return int(valor)
    except ValueError:
        raise ValidationError({nombre: 'Debe ser un número entero.'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def perfil_estudiante(request):
    """Perfil del estudiante autenticado (o de uno específico si es coordinación).

    ?fecha=AAAA-MM-DD reconstruye el perfil al final de ese día (ADR 4.3).
    """
    estudiante = estudiante_visible(request.user, _entero(request, 'estudiante_id'))

    momento = None
    fecha = request.query_params.get('fecha')
    if fecha:
        dia = parse_date(fecha)
        if dia is None:
            raise ValidationError({'fecha': 'Use el formato AAAA-MM-DD.'})
        momento = fin_del_dia(dia)

    perfil = calcular_perfil(estudiante, momento)
    calificaciones = (Calificacion.objects.filter(estudiante=estudiante)
                      .select_related('asignatura', 'periodo')
                      .order_by('periodo__fecha_inicio', 'asignatura__codigo', 'intento'))
    perfil['historial'] = CalificacionSerializer(calificaciones, many=True).data
    perfil['estudiante'] = {
        'id': estudiante.id,
        'codigo': estudiante.codigo,
        'nombre': estudiante.user.get_full_name() or estudiante.user.username,
        'programa': estudiante.programa.nombre if estudiante.programa else None,
        'facultad': estudiante.programa.facultad.nombre if estudiante.programa else None,
        'cohorte': estudiante.cohorte,
    }
    return Response(perfil)


@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def corregir_calificacion(request, pk):
    """Corrección de nota con auditoría (solo coordinación)."""
    if not request.user.is_staff:
        return Response({'detail': 'Solo coordinación puede corregir notas'}, status=status.HTTP_403_FORBIDDEN)

    serializer = CorreccionCalificacionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        calificacion = corregir_nota(pk, serializer.validated_data['nota'],
                                     serializer.validated_data['motivo'], request.user)
    except NotaSinCambios:
        return Response({'detail': 'La nota ya tiene ese valor'}, status=status.HTTP_400_BAD_REQUEST)
    return Response(CalificacionSerializer(calificacion).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def tablero_coordinacion(request):
    """Tablero agregado (solo coordinación).

    Filtros: ?facultad=<id>&programa=<id>&cohorte=<texto>&periodo=<id>
    """
    if not request.user.is_staff:
        return Response({'detail': 'Solo coordinación'}, status=status.HTTP_403_FORBIDDEN)

    return Response(calcular_tablero(
        facultad=_entero(request, 'facultad'),
        programa=_entero(request, 'programa'),
        cohorte=request.query_params.get('cohorte') or None,
        periodo=_entero(request, 'periodo'),
    ))
