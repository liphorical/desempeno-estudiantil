"""Configuración de Gunicorn (se carga sola desde el directorio de trabajo /app)."""
import os

bind = '0.0.0.0:8000'
workers = int(os.environ.get('GUNICORN_WORKERS', '3'))
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '30'))

# Registro de acceso en stdout (docker compose logs). Permite ver qué réplica
# atendió cada solicitud y cuánto tardó (%(M)s = milisegundos).
accesslog = '-'
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(M)sms "%(a)s"'
