"""API REST (JSON). La interfaz web está en views_web.py y usa las mismas reglas."""
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Calificacion
from .permisos import estudiante_visible
from .serializers import (
    CalificacionSerializer,
    CorreccionCalificacionSerializer,
    ErrorSerializer,
    PerfilSerializer,
    TableroSerializer,
)
from .services import NotaSinCambios, calcular_perfil, calcular_tablero, corregir_nota, fin_del_dia

NO_AUTENTICADO = OpenApiResponse(ErrorSerializer, description='Sin credenciales o credenciales inválidas.')
SOLO_COORDINACION = OpenApiResponse(ErrorSerializer, description='La cuenta no es de coordinación.')
PARAMETRO_INVALIDO = OpenApiResponse(OpenApiTypes.OBJECT, description='Parámetro inválido: {"<campo>": "<mensaje>"}.')


def _entero(request, nombre):
    valor = request.query_params.get(nombre)
    if valor in (None, ''):
        return None
    try:
        return int(valor)
    except ValueError:
        raise ValidationError({nombre: 'Debe ser un número entero.'}) from None


@extend_schema(
    operation_id='perfil',
    summary='Perfil académico y rutas de fortalecimiento',
    tags=['Estudiante'],
    parameters=[
        OpenApiParameter('fecha', OpenApiTypes.DATE,
                         description='Reconstruye el perfil al final de ese día (ADR 4.3).'),
        OpenApiParameter('estudiante_id', OpenApiTypes.INT,
                         description='Solo coordinación. Un estudiante que pide un expediente ajeno recibe 404.'),
    ],
    responses={
        200: PerfilSerializer,
        400: PARAMETRO_INVALIDO,
        401: NO_AUTENTICADO,
        404: OpenApiResponse(ErrorSerializer, description='Expediente inexistente o ajeno.'),
    },
)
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


@extend_schema(
    operation_id='corregir_calificacion',
    summary='Corregir una nota (queda auditada)',
    tags=['Coordinación'],
    request=CorreccionCalificacionSerializer,
    responses={
        200: CalificacionSerializer,
        400: OpenApiResponse(OpenApiTypes.OBJECT,
                             description='Nota fuera de rango, motivo vacío o la nota ya tiene ese valor.'),
        401: NO_AUTENTICADO,
        403: SOLO_COORDINACION,
        404: OpenApiResponse(ErrorSerializer, description='Calificación inexistente.'),
    },
)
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


@extend_schema(
    operation_id='tablero',
    summary='Tablero agregado por área con filtros',
    tags=['Coordinación'],
    parameters=[
        OpenApiParameter('facultad', OpenApiTypes.INT),
        OpenApiParameter('programa', OpenApiTypes.INT),
        OpenApiParameter('cohorte', OpenApiTypes.STR, description='Por ejemplo 2024-1.'),
        OpenApiParameter('periodo', OpenApiTypes.INT),
    ],
    responses={200: TableroSerializer, 400: PARAMETRO_INVALIDO, 401: NO_AUTENTICADO, 403: SOLO_COORDINACION},
)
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
