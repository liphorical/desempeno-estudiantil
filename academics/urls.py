from django.urls import path
from . import views

urlpatterns = [
    path('perfil/', views.perfil_estudiante, name='perfil'),
    path('calificaciones/<int:pk>/', views.corregir_calificacion, name='corregir_calificacion'),
    path('tablero/', views.tablero_coordinacion, name='tablero'),
]
