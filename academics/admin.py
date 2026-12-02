from django.contrib import admin

from .models import (
    Area,
    Asignatura,
    Calificacion,
    Estudiante,
    Facultad,
    HistorialCalificacion,
    Periodo,
    Programa,
    VersionRegla,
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
