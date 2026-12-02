# Debian 13 + Python 3.13: 0 vulnerabilidades críticas frente a 2 de bookworm/3.12 (Grype, docs/seguridad.md).
FROM python:3.13-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Sin apt-get ni compilador: psycopg2-binary trae libpq incluida. Menos paquetes en la
# imagen = menos superficie de ataque y menos vulnerabilidades en el SBOM (RA9).
COPY requirements.txt .
# pip se desinstala al final: no se usa en ejecución y era el único paquete Python con avisos.
RUN pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip

# Usuario sin privilegios: si alguien explotara la aplicación, no sería root en el contenedor.
# staticfiles se crea con este dueño para que collectstatic pueda escribir en el volumen.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/staticfiles \
    && chown app:app /app/staticfiles
COPY --chown=root:root . .
USER app

EXPOSE 8000

# collectstatic al arrancar: el volumen static_volume solo se llena desde la
# imagen la primera vez, así que hacerlo en el build dejaría archivos viejos.
# Workers, puerto y registro de acceso en gunicorn.conf.py (GUNICORN_WORKERS en .env).
CMD ["sh", "-c", "python manage.py collectstatic --noinput && exec gunicorn config.wsgi:application"]
