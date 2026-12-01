from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.contrib.auth.models import User
from .models import Estudiante, Calificacion, HistorialCalificacion
from .serializers import CalificacionSerializer, CorreccionCalificacionSerializer
from .services import calcular_perfil_por_areas

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def perfil_estudiante(request):
    """Perfil del estudiante autenticado (o de uno específico si es staff)."""
    fecha = request.query_params.get('fecha')
    estudiante_id = request.query_params.get('estudiante_id')

    if estudiante_id and request.user.is_staff:
        estudiante = get_object_or_404(Estudiante, id=estudiante_id)
    else:
        try:
            estudiante = request.user.estudiante
        except Estudiante.DoesNotExist:
            return Response({'detail': 'No tienes perfil de estudiante'}, status=404)

    perfil = calcular_perfil_por_areas(estudiante, fecha=fecha)
    calificaciones = Calificacion.objects.filter(estudiante=estudiante).select_related('asignatura', 'periodo')
    perfil['historial'] = CalificacionSerializer(calificaciones, many=True).data
    perfil['estudiante'] = {
        'codigo': estudiante.codigo,
        'nombre': estudiante.user.get_full_name() or estudiante.user.username,
        'cohorte': estudiante.cohorte
    }
    return Response(perfil)

@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def corregir_calificacion(request, pk):
    """Corrección de nota con auditoría (solo staff)."""
    if not request.user.is_staff:
        return Response({'detail': 'Solo coordinación puede corregir notas'}, status=403)

    calificacion = get_object_or_404(Calificacion, pk=pk)
    serializer = CorreccionCalificacionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    nueva_nota = serializer.validated_data['nota']
    motivo = serializer.validated_data['motivo']

    if calificacion.nota == nueva_nota:
        return Response({'detail': 'La nota ya tiene ese valor'}, status=400)

    with transaction.atomic():
        HistorialCalificacion.objects.create(
            calificacion=calificacion,
            nota_anterior=calificacion.nota,
            nota_nueva=nueva_nota,
            motivo=motivo,
            usuario=request.user
        )
        calificacion.nota = nueva_nota
        calificacion.estado = 'DEFINITIVA'
        calificacion.save()

    return Response(CalificacionSerializer(calificacion).data)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def tablero_coordinacion(request):
    """Tablero agregado (solo staff)."""
    if not request.user.is_staff:
        return Response({'detail': 'Solo coordinación'}, status=403)

    # Simplificado: promedio global por área (se puede filtrar por query params)
    from django.db.models import Avg, Count
    from .models import Area

    areas = Area.objects.all()
    resultado = []
    for area in areas:
        cals = Calificacion.objects.filter(
            asignatura__area=area,
            estado='DEFINITIVA'
        )
        # Último intento por estudiante+asignatura (simplificado)
        promedio = cals.aggregate(avg=Avg('nota'))['avg']
        resultado.append({
            'area': area.nombre,
            'promedio': float(promedio) if promedio else None,
            'cantidad_notas': cals.count(),
            'estudiantes': cals.values('estudiante').distinct().count()
        })

    return Response({'areas': resultado})
