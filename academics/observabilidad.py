"""Observabilidad (RA8): registros, métricas y trazas correlacionados por request_id.

- Registros: JSON en stdout. Cada línea lleva el request_id que genera Nginx
  (cabecera X-Request-ID) y el trace_id de OpenTelemetry.
- Métricas: Prometheus en /metrics (solo red interna; Nginx lo bloquea). Con
  varios workers de Gunicorn se usa el modo multiproceso de prometheus_client.
- Trazas: OpenTelemetry → Jaeger (OTLP/HTTP). Se activan en cada worker de
  Gunicorn (gunicorn.conf.py) solo si OTEL_EXPORTER_OTLP_ENDPOINT está definida.

Indicador de servicio (SLI): proporción de consultas (perfil y tablero, API y web)
respondidas sin error 5xx en menos de 300 ms. Meta (SLO): 99 % en ventanas de
5 minutos. Ver observabilidad/prometheus/reglas.yml.
"""
import contextvars
import json
import logging
import os
import time
import uuid

from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from opentelemetry import trace
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from prometheus_client import REGISTRY as REGISTRO_GLOBAL

logger = logging.getLogger('academics.solicitudes')
request_id_actual = contextvars.ContextVar('request_id', default='-')

# --------------------------------------------------------------------------- métricas
SOLICITUDES = Counter('app_solicitudes', 'Solicitudes HTTP atendidas por Django', ['metodo', 'ruta', 'estado'])
DURACION = Histogram(
    'app_duracion_segundos', 'Tiempo de respuesta de Django por ruta y clase de estado (2xx, 4xx, 5xx)',
    ['metodo', 'ruta', 'clase'],
    buckets=(0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 5),  # 0,3 s = umbral del SLO
)
ERRORES_BD = Counter('app_errores_base_datos', 'Solicitudes que fallaron por la base de datos')
ACCESOS_DENEGADOS = Counter('app_accesos_denegados', 'Respuestas 403/404 a usuarios autenticados', ['estado'])
CORRECCIONES = Counter('app_correcciones', 'Correcciones de nota', ['resultado'])

RUTAS_SIN_METRICA = {'metrics', 'salud/'}


def _ruta(request):
    """Patrón de la URL (p. ej. api/calificaciones/<int:pk>/) para no crear una serie por id."""
    coincidencia = getattr(request, 'resolver_match', None)
    return coincidencia.route if coincidencia else 'no_encontrada'


def _usuario(request):
    """Nombre del usuario autenticado, sin fallar si la base de datos no responde."""
    try:
        usuario = getattr(request, 'user', None)
        return usuario.username if usuario is not None and usuario.is_authenticated else None
    except DatabaseError:
        return None


def _trace_id():
    contexto = trace.get_current_span().get_span_context()
    return format(contexto.trace_id, '032x') if contexto.is_valid else None


# --------------------------------------------------------------------------- registros
class FiltroSolicitud(logging.Filter):
    """Agrega request_id y trace_id a todos los registros, también los de Django."""

    def filter(self, registro):
        registro.request_id = request_id_actual.get()
        registro.trace_id = _trace_id() or '-'
        return True


class FormatoJSON(logging.Formatter):
    CAMPOS_ESTANDAR = set(vars(logging.makeLogRecord({}))) | {'message', 'asctime', 'request_id', 'trace_id'}

    def format(self, registro):
        datos = {
            'fecha': self.formatTime(registro, '%Y-%m-%dT%H:%M:%S%z'),
            'nivel': registro.levelname,
            'logger': registro.name,
            'mensaje': registro.getMessage(),
            'request_id': getattr(registro, 'request_id', '-'),
            'trace_id': getattr(registro, 'trace_id', '-'),
        }
        datos.update({k: v for k, v in vars(registro).items() if k not in self.CAMPOS_ESTANDAR})
        if registro.exc_info:
            datos['excepcion'] = self.formatException(registro.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)


# --------------------------------------------------------------------------- middleware
class ObservabilidadMiddleware:
    """Correlaciona cada solicitud (request_id ↔ trace_id), registra métricas y una línea de log,
    y convierte una caída de la base de datos en un 503 que muestra el código de la solicitud."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = (request.META.get('HTTP_X_REQUEST_ID') or uuid.uuid4().hex)[:64]
        request.request_id = request_id
        token = request_id_actual.set(request_id)
        try:
            return self._atender(request, request_id)
        finally:
            request_id_actual.reset(token)

    def _atender(self, request, request_id):
        trace.get_current_span().set_attribute('request.id', request_id)
        inicio = time.perf_counter()
        respuesta = self.get_response(request)
        duracion = time.perf_counter() - inicio

        ruta = _ruta(request)
        respuesta['X-Request-ID'] = request_id
        trace_id = _trace_id()
        if trace_id:
            respuesta['X-Trace-ID'] = trace_id

        if ruta not in RUTAS_SIN_METRICA:
            usuario = _usuario(request)
            SOLICITUDES.labels(request.method, ruta, str(respuesta.status_code)).inc()
            DURACION.labels(request.method, ruta, f'{respuesta.status_code // 100}xx').observe(duracion)
            if respuesta.status_code in (403, 404) and usuario:
                ACCESOS_DENEGADOS.labels(str(respuesta.status_code)).inc()
            logger.info('solicitud', extra={
                'metodo': request.method, 'ruta': ruta, 'path': request.path,
                'estado': respuesta.status_code, 'duracion_ms': round(duracion * 1000, 1), 'usuario': usuario,
            })
        return respuesta

    def process_exception(self, request, excepcion):
        if not isinstance(excepcion, DatabaseError):
            return None
        ERRORES_BD.inc()
        span = trace.get_current_span()
        span.record_exception(excepcion)
        span.set_status(trace.Status(trace.StatusCode.ERROR, 'Base de datos no disponible'))
        logger.error('Base de datos no disponible', exc_info=excepcion,
                     extra={'ruta': _ruta(request), 'path': request.path})
        datos = {'detail': 'Servicio no disponible temporalmente. Intente de nuevo en unos minutos.',
                 'request_id': request.request_id}
        if request.path.startswith('/api/'):
            respuesta = JsonResponse(datos, status=503)
        else:
            # Sin RequestContext: los procesadores de contexto consultarían al usuario en la base caída.
            respuesta = HttpResponse(render_to_string('503.html', datos), status=503)
        respuesta['Retry-After'] = '30'
        return respuesta


# --------------------------------------------------------------------------- vistas
def salud(request):
    """Comprobación de vida y de la base de datos (Docker healthcheck, Prometheus, despliegue)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        return JsonResponse({'estado': 'ok', 'base_de_datos': 'ok'})
    except DatabaseError:
        return JsonResponse({'estado': 'degradado', 'base_de_datos': 'no disponible'}, status=503)


def metricas(request):
    """Métricas de Prometheus. Nginx bloquea /metrics; Prometheus lo lee directo en web:8000."""
    directorio = os.environ.get('PROMETHEUS_MULTIPROC_DIR')
    if directorio:
        from prometheus_client import multiprocess
        registro = CollectorRegistry()
        multiprocess.MultiProcessCollector(registro)
    else:
        registro = REGISTRO_GLOBAL
    return HttpResponse(generate_latest(registro), content_type=CONTENT_TYPE_LATEST)


# --------------------------------------------------------------------------- trazas
def configurar_trazas():
    """Activa OpenTelemetry en este proceso (se llama en cada worker, después del fork)."""
    if not os.environ.get('OTEL_EXPORTER_OTLP_ENDPOINT'):
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.django import DjangoInstrumentor
    from opentelemetry.instrumentation.psycopg2 import Psycopg2Instrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    proveedor = TracerProvider(resource=Resource.create({
        'service.name': os.environ.get('OTEL_SERVICE_NAME', 'desempeno-estudiantil'),
        'service.instance.id': os.environ.get('HOSTNAME', 'local'),
    }))
    proveedor.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(proveedor)
    DjangoInstrumentor().instrument()
    Psycopg2Instrumentor().instrument(enable_commenter=False)
    return True
