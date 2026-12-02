from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views

urlpatterns = [
    path('perfil/', views.perfil_estudiante, name='perfil_api'),
    path('calificaciones/<int:pk>/', views.corregir_calificacion, name='corregir_calificacion'),
    path('tablero/', views.tablero_coordinacion, name='tablero_api'),
    path('esquema/', SpectacularAPIView.as_view(), name='esquema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='esquema'), name='docs'),
]
