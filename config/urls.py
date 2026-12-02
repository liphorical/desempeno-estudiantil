from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('academics.urls')),
    path('cuentas/ingresar/', auth_views.LoginView.as_view(template_name='academics/login.html',
                                                           redirect_authenticated_user=True), name='login'),
    path('cuentas/salir/', auth_views.LogoutView.as_view(), name='logout'),
    path('', include('academics.urls_web')),
]
