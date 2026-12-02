from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Calificacion, Estudiante, HistorialCalificacion
from .serializers import CalificacionSerializer, CorreccionCalificacionSerializer
from .services import calcular_perfil, calcular_tablero, fin_del_dia


def _entero(request, nombre):
    valor = request.query_params.get(nombre)
    if valor in (None, ''):
        return None
    try:
        return int(valor)
    except ValueError:
        raise ValidationError({nombre: 'Debe ser un número entero.'})


def _estudiante_solicitado(request):
    """Aislamiento de datos (ADR 4.2): un estudiante solo ve su expediente.

    Si pide el de otra persona recibe 404, para no revelar si existe.
    """
    estudiante_id = _entero(request, 'estudiante_id')
    propio = Estudiante.objects.filter(user=request.user).first()

    if estudiante_id is not None:
        if request.user.is_staff:
            return get_object_or_404(Estudiante, id=estudiante_id)
        if propio is not None and propio.id == estudiante_id:
            return propio
        raise NotFound('Expediente no encontrado.')

    if propio is None:
        raise NotFound('No tienes perfil de estudiante.')
    return propio


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def perfil_estudiante(request):
    """Perfil del estudiante autenticado (o de uno específico si es coordinación).

    ?fecha=AAAA-MM-DD reconstruye el perfil al final de ese día (ADR 4.3).
    """
    estudiante = _estudiante_solicitado(request)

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
    nueva_nota = serializer.validated_data['nota']
    motivo = serializer.validated_data['motivo']

    with transaction.atomic():
        # El bloqueo evita que dos correcciones simultáneas lean la misma nota anterior.
        calificacion = get_object_or_404(Calificacion.objects.select_for_update(), pk=pk)
        if calificacion.nota == nueva_nota and calificacion.estado == 'DEFINITIVA':
            return Response({'detail': 'La nota ya tiene ese valor'}, status=status.HTTP_400_BAD_REQUEST)

        HistorialCalificacion.objects.create(
            calificacion=calificacion,
            nota_anterior=calificacion.nota,
            estado_anterior=calificacion.estado,
            nota_nueva=nueva_nota,
            motivo=motivo,
            usuario=request.user,
        )
        calificacion.nota = nueva_nota
        calificacion.estado = 'DEFINITIVA'
        calificacion.save()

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
