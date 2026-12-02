FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# collectstatic al arrancar: el volumen static_volume solo se llena desde la
# imagen la primera vez, así que hacerlo en el build dejaría archivos viejos.
# Workers, puerto y registro de acceso en gunicorn.conf.py (GUNICORN_WORKERS en .env).
CMD ["sh", "-c", "python manage.py collectstatic --noinput && exec gunicorn config.wsgi:application"]
