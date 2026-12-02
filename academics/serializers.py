from rest_framework import serializers

from .models import Calificacion, Estudiante


class CalificacionSerializer(serializers.ModelSerializer):
    # Declarado explícitamente: el límite automático de PositiveIntegerField depende
    # del motor (SQLite vs PostgreSQL) y haría que el contrato OpenAPI variara.
    intento = serializers.IntegerField(min_value=1)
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


# ---------------------------------------------------------------------------
# Serializers de respuesta: solo describen el contrato OpenAPI (docs/openapi.yaml).
# Las vistas devuelven diccionarios calculados en services.py; las pruebas de
# contrato validan esas respuestas contra el esquema generado desde estas clases.
# ---------------------------------------------------------------------------

class ErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()


class ReglaAplicadaSerializer(serializers.Serializer):
    id = serializers.IntegerField(allow_null=True, help_text='Versión de reglas usada (null = reglas por defecto).')
    descripcion = serializers.CharField(allow_blank=True)
    umbral_refuerzo = serializers.FloatField()
    umbral_fortaleza = serializers.FloatField()
    umbral_nivel2 = serializers.FloatField()
    vigente_desde = serializers.DateTimeField(allow_null=True)


class NotaUsadaSerializer(serializers.Serializer):
    calificacion_id = serializers.IntegerField()
    asignatura = serializers.CharField()
    periodo = serializers.CharField()
    nota = serializers.FloatField()
    creditos = serializers.IntegerField()
    intento = serializers.IntegerField()


class AreaPerfilSerializer(serializers.Serializer):
    area = serializers.CharField()
    promedio = serializers.FloatField(allow_null=True, help_text='Sin redondear; null si no hay notas definitivas.')
    promedio_mostrado = serializers.CharField(allow_null=True, help_text='Dos decimales, para mostrar.')
    creditos = serializers.IntegerField()
    cantidad_notas = serializers.IntegerField()
    requiere_refuerzo = serializers.BooleanField()
    es_fortaleza = serializers.BooleanField()
    nivel_ruta = serializers.IntegerField(allow_null=True, help_text='1 o 2 (RN-08); null si no requiere refuerzo.')
    actividades = serializers.ListField(child=serializers.CharField(), help_text='Secuencia recomendada.')
    regla = serializers.CharField(help_text='Regla aplicada, explicada.')
    notas_usadas = NotaUsadaSerializer(many=True)
    intentos_anteriores = NotaUsadaSerializer(many=True)
    observacion = serializers.CharField(allow_null=True)


class PeriodoPerfilSerializer(serializers.Serializer):
    periodo = serializers.CharField()
    promedio = serializers.FloatField(allow_null=True)
    promedio_mostrado = serializers.CharField(allow_null=True)
    creditos = serializers.IntegerField()
    cantidad_notas = serializers.IntegerField()
    asignaturas_cursadas = serializers.IntegerField()


class EstudiantePerfilSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    codigo = serializers.CharField()
    nombre = serializers.CharField()
    programa = serializers.CharField(allow_null=True)
    facultad = serializers.CharField(allow_null=True)
    cohorte = serializers.CharField()


class PerfilSerializer(serializers.Serializer):
    fecha_consulta = serializers.DateTimeField(allow_null=True, help_text='null = estado actual.')
    regla_aplicada = ReglaAplicadaSerializer()
    fortalezas = serializers.ListField(child=serializers.CharField())
    areas_con_refuerzo = serializers.ListField(child=serializers.CharField())
    areas = AreaPerfilSerializer(many=True)
    periodos = PeriodoPerfilSerializer(many=True)
    historial = CalificacionSerializer(many=True)
    estudiante = EstudiantePerfilSerializer()


class FiltrosTableroSerializer(serializers.Serializer):
    facultad = serializers.IntegerField(allow_null=True)
    programa = serializers.IntegerField(allow_null=True)
    cohorte = serializers.CharField(allow_null=True)
    periodo = serializers.IntegerField(allow_null=True)


class TotalesTableroSerializer(serializers.Serializer):
    estudiantes = serializers.IntegerField()
    cantidad_notas = serializers.IntegerField()


class AreaTableroSerializer(serializers.Serializer):
    area = serializers.CharField()
    promedio = serializers.FloatField(allow_null=True)
    promedio_mostrado = serializers.CharField(allow_null=True)
    estudiantes = serializers.IntegerField()
    cantidad_notas = serializers.IntegerField()


class TableroSerializer(serializers.Serializer):
    filtros = FiltrosTableroSerializer()
    totales = TotalesTableroSerializer()
    areas = AreaTableroSerializer(many=True)
