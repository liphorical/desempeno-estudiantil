import os
import sys
from pathlib import Path

from config.seguridad import validar_clave_secreta

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-dev-key-change-in-production')
DEBUG = os.environ.get('DJANGO_DEBUG', 'False').lower() == 'true'
EJECUTANDO_PRUEBAS = 'test' in sys.argv
# En producción (DEBUG=False) no se arranca con una clave del repositorio (RA9).
validar_clave_secreta(SECRET_KEY, DEBUG or EJECUTANDO_PRUEBAS)
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '*').split(',')

# Con HTTPS (certificado en Nginx), DJANGO_HTTPS=True activa cookies seguras, redirección
# y HSTS. El sandbox usa HTTP: es una amenaza documentada (docs/seguridad.md).
HTTPS = os.environ.get('DJANGO_HTTPS', 'False').lower() == 'true'
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = HTTPS
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30 if HTTPS else 0
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https') if HTTPS else None
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True          # ningún script de la interfaz lee el token CSRF
SESSION_COOKIE_AGE = 60 * 60 * 8     # una jornada; antes eran dos semanas (valor de Django)
X_FRAME_OPTIONS = 'DENY'

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'drf_spectacular',
    'drf_spectacular_sidecar',
    'academics',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # request_id, métricas, registro por solicitud y 503 si cae la base (RA8)
    'academics.observabilidad.ObservabilidadMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('POSTGRES_DB', 'desempeno'),
        'USER': os.environ.get('POSTGRES_USER', 'desempeno_user'),
        'PASSWORD': os.environ.get('POSTGRES_PASSWORD', 'password'),
        'HOST': os.environ.get('DB_HOST', 'db'),
        'PORT': os.environ.get('DB_PORT', '5432'),
        # Reutiliza la conexión entre solicitudes. Con 0 (valor por defecto de Django) cada
        # solicitud abría una conexión nueva: ~10 ms de autenticación SCRAM y un proceso
        # nuevo en PostgreSQL, más que el cálculo del perfil (~4 ms). Ver prueba de carga.
        'CONN_MAX_AGE': int(os.environ.get('DB_CONN_MAX_AGE', '60')),
        'CONN_HEALTH_CHECKS': True,
    }
}

# Permite ejecutar las pruebas rápidas sin PostgreSQL: DB_ENGINE=sqlite python manage.py test
if os.environ.get('DB_ENGINE') == 'sqlite':
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Registros en JSON por stdout (docker compose logs), con request_id y trace_id (RA8).
# Durante las pruebas automatizadas solo se muestran advertencias y errores.
NIVEL_REGISTRO = os.environ.get('LOG_LEVEL', 'WARNING' if EJECUTANDO_PRUEBAS else 'INFO')
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {'solicitud': {'()': 'academics.observabilidad.FiltroSolicitud'}},
    'formatters': {'json': {'()': 'academics.observabilidad.FormatoJSON'}},
    'handlers': {
        'consola': {'class': 'logging.StreamHandler', 'stream': 'ext://sys.stdout',
                    'formatter': 'json', 'filters': ['solicitud']},
    },
    'root': {'handlers': ['consola'], 'level': NIVEL_REGISTRO},
    'loggers': {
        # El middleware ya registra cada solicitud; se evita la línea duplicada de Django.
        'django.request': {'level': 'CRITICAL'},
        'django.server': {'level': 'WARNING'},
    },
}

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'inicio'
LOGOUT_REDIRECT_URL = 'login'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        # Basic va primero para que una petición sin credenciales reciba 401 (no 403).
        'rest_framework.authentication.BasicAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# Contrato OpenAPI (docs/openapi.yaml). Swagger UI se sirve desde static (sidecar), sin CDN.
SPECTACULAR_SETTINGS = {
    'TITLE': 'API de Desempeño Estudiantil',
    'DESCRIPTION': ('Perfil académico, rutas de fortalecimiento y tablero de coordinación (Grupo 2). '
                    'Autenticación HTTP Basic o sesión de Django. Las reglas de negocio están en ADR-001.'),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SERVE_PERMISSIONS': ['rest_framework.permissions.AllowAny'],
    'SWAGGER_UI_DIST': 'SIDECAR',
    'SWAGGER_UI_FAVICON_HREF': 'SIDECAR',
    'COMPONENT_SPLIT_REQUEST': True,
}
