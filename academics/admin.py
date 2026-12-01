from django.contrib import admin
from .models import (
    Facultad, Programa, Estudiante, Area, Asignatura,
    Periodo, Calificacion, HistorialCalificacion, VersionRegla
)

admin.site.register(Facultad)
admin.site.register(Programa)
admin.site.register(Estudiante)
admin.site.register(Area)
admin.site.register(Asignatura)
admin.site.register(Periodo)
admin.site.register(Calificacion)
admin.site.register(HistorialCalificacion)
admin.site.register(VersionRegla)
