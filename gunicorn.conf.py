"""Configuración de Gunicorn (se carga sola desde el directorio de trabajo /app)."""
import os
import shutil

# post_fork activa OpenTelemetry antes de que Gunicorn importe config/wsgi.py; sin esto el
# instrumentador de Django configuraría unos ajustes vacíos.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

bind = '0.0.0.0:8000'
workers = int(os.environ.get('GUNICORN_WORKERS', '3'))
timeout = int(os.environ.get('GUNICORN_TIMEOUT', '30'))

# El registro de cada solicitud lo escribe Django en JSON (academics/observabilidad.py),
# con request_id, trace_id, usuario, estado y duración. Aquí solo errores de Gunicorn.
accesslog = None
errorlog = '-'

# Métricas de Prometheus compartidas entre workers (modo multiproceso de prometheus_client).
# La variable debe existir antes de que los workers importen la aplicación.
# Directorio privado del contenedor; solo lo usan los procesos de Gunicorn.
os.environ.setdefault('PROMETHEUS_MULTIPROC_DIR', '/tmp/prometheus-metricas')  # noqa: S108


def on_starting(server):
    directorio = os.environ['PROMETHEUS_MULTIPROC_DIR']
    shutil.rmtree(directorio, ignore_errors=True)
    os.makedirs(directorio, exist_ok=True)


def post_fork(server, worker):
    # OpenTelemetry usa hilos de exportación: se inicia en cada worker, después del fork.
    from academics.observabilidad import configurar_trazas
    if configurar_trazas():
        server.log.info('Trazas OpenTelemetry activas en el worker %s', worker.pid)


def child_exit(server, worker):
    from prometheus_client import multiprocess
    multiprocess.mark_process_dead(worker.pid)
