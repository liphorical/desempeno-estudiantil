from rest_framework import serializers
from .models import Calificacion, HistorialCalificacion, Estudiante

class CalificacionSerializer(serializers.ModelSerializer):
    asignatura_nombre = serializers.CharField(source='asignatura.nombre', read_only=True)
    asignatura_codigo = serializers.CharField(source='asignatura.codigo', read_only=True)
    creditos = serializers.IntegerField(source='asignatura.creditos', read_only=True)
    periodo_nombre = serializers.CharField(source='periodo.nombre', read_only=True)

    class Meta:
        model = Calificacion
        fields = [
            'id', 'asignatura', 'asignatura_nombre', 'asignatura_codigo', 'creditos',
            'periodo', 'periodo_nombre', 'nota', 'estado', 'intento', 'updated_at'
        ]
        read_only_fields = ['id', 'updated_at']

class CorreccionCalificacionSerializer(serializers.Serializer):
    nota = serializers.DecimalField(max_digits=3, decimal_places=1, min_value=0, max_value=5)
    motivo = serializers.CharField(max_length=500)

class EstudianteBasicoSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source='user.get_full_name', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Estudiante
        fields = ['id', 'codigo', 'nombre', 'username', 'cohorte', 'programa']
