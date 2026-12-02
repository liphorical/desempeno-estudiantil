from django.urls import path

from . import views_web

urlpatterns = [
    path('', views_web.inicio, name='inicio'),
    path('perfil/', views_web.perfil, name='perfil'),
    path('tablero/', views_web.tablero, name='tablero'),
    path('calificaciones/<int:pk>/corregir/', views_web.corregir, name='corregir'),
]
