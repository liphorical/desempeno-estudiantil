from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Facultad(models.Model):
    nombre = models.CharField(max_length=200)
    def __str__(self):
        return self.nombre

class Programa(models.Model):
    nombre = models.CharField(max_length=200)
    facultad = models.ForeignKey(Facultad, on_delete=models.CASCADE)
    def __str__(self):
        return self.nombre

class Estudiante(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='estudiante')
    codigo = models.CharField(max_length=20, unique=True)
    programa = models.ForeignKey(Programa, on_delete=models.SET_NULL, null=True)
    cohorte = models.CharField(max_length=10)
    def __str__(self):
        return f"{self.codigo} - {self.user.get_full_name()}"

class Area(models.Model):
    nombre = models.CharField(max_length=100)
    def __str__(self):
        return self.nombre

class Asignatura(models.Model):
    nombre = models.CharField(max_length=200)
    codigo = models.CharField(max_length=20, unique=True)
    creditos = models.PositiveIntegerField()
    area = models.ForeignKey(Area, on_delete=models.SET_NULL, null=True)
    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

class Periodo(models.Model):
    nombre = models.CharField(max_length=50)  # ej. 2024-1
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    def __str__(self):
        return self.nombre

class Calificacion(models.Model):
    ESTADO_CHOICES = [
        ('DEFINITIVA', 'Definitiva'),
        ('RETIRADA', 'Retirada'),
        ('PENDIENTE', 'Pendiente'),
    ]
    estudiante = models.ForeignKey(Estudiante, on_delete=models.CASCADE, related_name='calificaciones')
    asignatura = models.ForeignKey(Asignatura, on_delete=models.CASCADE)
    periodo = models.ForeignKey(Periodo, on_delete=models.CASCADE)
    # Nula para asignaturas PENDIENTE o RETIRADA (RN-03, RN-04).
    nota = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True,
                               validators=[MinValueValidator(0), MaxValueValidator(5)])
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='DEFINITIVA')
    intento = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('estudiante', 'asignatura', 'periodo', 'intento')

    def __str__(self):
        return f"{self.estudiante.codigo} - {self.asignatura.codigo} - {self.nota}"

class HistorialCalificacion(models.Model):
    calificacion = models.ForeignKey(Calificacion, on_delete=models.CASCADE, related_name='historial')
    nota_anterior = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    # Estado antes de la corrección; permite reconstruir el perfil en una fecha pasada (ADR 4.3).
    estado_anterior = models.CharField(max_length=20, blank=True, default='')
    nota_nueva = models.DecimalField(max_digits=3, decimal_places=1)
    motivo = models.TextField()
    usuario = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    fecha = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Cambio {self.calificacion_id}: {self.nota_anterior} → {self.nota_nueva}"

class VersionRegla(models.Model):
    umbral_refuerzo = models.DecimalField(max_digits=3, decimal_places=1, default=3.2)
    umbral_fortaleza = models.DecimalField(max_digits=3, decimal_places=1, default=4.0)
    umbral_nivel2 = models.DecimalField(max_digits=3, decimal_places=1, default=2.5)
    vigente_desde = models.DateTimeField()
    descripcion = models.TextField(blank=True)

    def __str__(self):
        return f"Reglas desde {self.vigente_desde}"
