# Desempeño Estudiantil y Rutas de Fortalecimiento

Sistema web para el seguimiento del desempeño académico de los estudiantes, cálculo de promedios ponderados por área y generación automática de **rutas de fortalecimiento** personalizadas.

**Grupo 2** — Especialización en Ingeniería de Software — Informática I  
**Autores:** Aura Milena Alba Suarez y Luis Daniel Lavado Carreno

---

## Objetivo

- Permitir a cada estudiante consultar su historial académico, promedios por periodo y por área, y las rutas de fortalecimiento recomendadas.
- Ofrecer a la coordinación académica un tablero agregado con filtros (facultad, programa, cohorte, periodo).
- Garantizar consistencia inmediata tras correcciones de notas, trazabilidad histórica y aislamiento de datos por rol.
- Desplegarse de forma sencilla en una instancia EC2 del Sandbox de **AWS Academy**.

## Arquitectura (resumen)

Decisión documentada en [ADR-001](ADR/ADR-001.md):

- **Cálculo dinámico** en cada consulta sobre PostgreSQL (con historial de calificaciones y versiones de reglas).
- **Stack:** Django 5.2 LTS (Python 3.13) + PostgreSQL 15 + Chart.js 4.4.1 (incluido en `academics/static`, licencia MIT) + Nginx.
- **Despliegue:** Docker Compose en una sola instancia EC2 (`t3.small` o `t3.medium`).
- Atributos priorizados: consistencia inmediata, resiliencia, seguridad e idempotencia.

Diagramas C4 y de secuencia se encuentran en la carpeta `img/` y dentro del ADR.

---

## Requisitos para el despliegue (AWS Academy Sandbox)

- Instancia EC2 con Ubuntu 22.04 o Amazon Linux 2 (recomendado: `t3.medium`).
- Puertos abiertos en el Security Group: **80** (HTTP) y **22** (SSH).
- Docker y Docker Compose instalados en la instancia.
- Al menos 20 GB de disco (el volumen EBS se usa para PostgreSQL).

---

## Despliegue rápido en EC2 (paso a paso)

### 1. Conectarse a la instancia y preparar el entorno

```bash
# Actualizar el sistema
sudo apt update && sudo apt upgrade -y   # Ubuntu
# o
sudo yum update -y                       # Amazon Linux

# Instalar Docker
sudo apt install -y docker.io docker-compose-v2   # Ubuntu
# o seguir la guía oficial de Docker para Amazon Linux

sudo usermod -aG docker $USER
# Cerrar sesión y volver a entrar para que el grupo tenga efecto
```

### 2. Clonar el repositorio

```bash
git clone https://github.com/liphorical/desempeno-estudiantil.git
cd desempeno-estudiantil
```

### 3. Configurar variables de entorno

```bash
cp .env.example .env
nano .env   # Editar los valores (especialmente SECRET_KEY y contraseñas)
```

Contenido mínimo del `.env`:

```env
POSTGRES_DB=desempeno
POSTGRES_USER=desempeno_user
POSTGRES_PASSWORD=cambia_esta_password_segura
DJANGO_SECRET_KEY=<generada con: python3 -c "import secrets; print(secrets.token_urlsafe(50))">
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=*
DEMO_PASSWORD=cambia_esta_password_demo
```

> **Importante:** nunca subas el archivo `.env` al repositorio. Ya está en `.gitignore`. Con `DJANGO_DEBUG=False`, Django **no arranca** si `DJANGO_SECRET_KEY` es la del ejemplo o tiene menos de 40 caracteres: con una clave conocida, cualquiera podría falsificar sesiones. En local, para desarrollar, use `DJANGO_DEBUG=True`.

### 4. Levantar los servicios

```bash
docker compose up -d --build
```

Esto inicia:
- Nginx (puerto 80) → proxy inverso
- Django (1 o 2 réplicas)
- PostgreSQL 15 (con volumen persistente)

### 5. Migraciones y datos de prueba

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py cargar_datos_prueba
```

`cargar_datos_prueba` carga el fixture `datos_prueba` y asigna a los usuarios de demostración la contraseña definida en `DEMO_PASSWORD` (las contraseñas no se guardan en el repositorio). Se puede ejecutar de nuevo: vuelve a dejar los datos en su estado inicial.

| Usuario | Rol | Programa / facultad | Cohorte | Qué cubre |
|---|---|---|---|---|
| `coordinacion` | Coordinación (staff, acceso a `/admin/`) | — | — | Tablero y correcciones |
| `estudiante1` (Ana) | Estudiante | Ing. de Sistemas / Ingeniería | 2024-1 | Caso de la ficha: Matemáticas 3,0 (2,0 × 2 cr + 3,5 × 4 cr) con ruta; Programación 4,2 como fortaleza; una nota pendiente |
| `estudiante2` (Bruno) | Estudiante | Lic. en Matemáticas / Ciencias y Educación | 2024-1 | Repetición (cuenta el último intento) y retiro |
| `estudiante3` (Camila) | Estudiante | Ing. Industrial / Ingeniería | 2024-2 | Otra cohorte; ruta de nivel 2 |

Los datos cubren dos periodos (2024-1 y 2024-2), dos facultades y tres programas. El umbral de refuerzo es 3,2.

### 6. Verificar que funciona

Abre en el navegador `http://<IP-PUBLICA-DE-LA-EC2>/` (en local, `http://localhost/`) e ingresa con un usuario demo y la contraseña de `DEMO_PASSWORD`:

| Página | Usuario | Qué muestra |
|---|---|---|
| `/perfil/` | `estudiante1`, `estudiante2`, `estudiante3` | Fortalezas, áreas con refuerzo, gráfico por área frente a los umbrales, rutas de fortalecimiento con la regla y las notas que las sustentan, desempeño por periodo, historial y consulta del perfil en una fecha pasada |
| `/tablero/` | `coordinacion` | Filtros por facultad, programa, cohorte y periodo; promedio por área con estudiantes y calificaciones que lo sustentan; lista de estudiantes con enlace a su perfil |
| `/perfil/?estudiante=<id>` | `coordinacion` | Perfil de un estudiante, con formulario para corregir notas (queda auditado en el historial) |
| `/admin/` | `coordinacion` | Administración de Django para cargar o editar datos |

**Recorrido de la prueba de la ficha:**

1. Ingresar como `estudiante1`. El perfil destaca Programación (4,20) y muestra la ruta de Matemáticas (3,00, nivel 1) con la regla y las dos notas que la sustentan.
2. Abrir `/perfil/?estudiante=2` con la misma cuenta. Debe responder "No encontrado" (acceso exclusivo al expediente propio).
3. Ingresar como `coordinacion` y aplicar en el tablero los filtros de facultad y programa.
4. Desde "Ver perfil" de Ana, corregir Álgebra Lineal a 4,0. Matemáticas pasa a 3,67 y ya no requiere refuerzo.
5. En "Ver el perfil al final del día", elegir una fecha anterior a la corrección. Se recupera la recomendación anterior (3,00, nivel 1).

Endpoints principales de la API (requieren autenticación; sin credenciales responden 401):

| Método y ruta | Quién | Qué hace |
|---|---|---|
| `GET /api/perfil/` | Estudiante | Perfil propio: promedio por área y por periodo, fortalezas, rutas con la regla aplicada e historial |
| `GET /api/perfil/?fecha=AAAA-MM-DD` | Estudiante / coordinación | Perfil reconstruido al final de ese día (recomendación anterior a una corrección) |
| `GET /api/perfil/?estudiante_id=<id>` | Coordinación | Perfil de cualquier estudiante (un estudiante recibe 404 si pide uno ajeno) |
| `PATCH /api/calificaciones/<id>/` | Coordinación | Corrige una nota: `{"nota": "4.0", "motivo": "..."}`. Queda auditada |
| `GET /api/tablero/?facultad=<id>&programa=<id>&cohorte=<texto>&periodo=<id>` | Coordinación | Promedio ponderado por área, con estudiantes y notas que lo sustentan; todos los filtros son opcionales |

Ejemplo:

```bash
curl -u estudiante1:$DEMO_PASSWORD http://localhost/api/perfil/
curl -u coordinacion:$DEMO_PASSWORD "http://localhost/api/tablero/?facultad=1"
```

Los logs se consultan con:

```bash
docker compose logs -f
```

---

## Estructura de servicios (docker-compose)

| Servicio | Descripción | Puerto | Memoria medida* |
|---|---|---|---|
| `nginx` | Proxy inverso y balanceador; registro JSON con `request_id` | 80 (público) | 3 MB |
| `web` | Aplicación Django con Gunicorn, 3 workers (puede escalarse) | 8000 (interno) | 184 MB por réplica |
| `db` | PostgreSQL 15 con volumen persistente | 5432 (interno) | 44 MB |
| `prometheus` | Métricas y alertas del SLO | 9090 (solo `127.0.0.1`) | 18 MB |
| `jaeger` | Trazas (en memoria) | 16686 (solo `127.0.0.1`) | 10 MB |

\* `docker stats` con los datos de la ficha y poco tráfico; crece con la carga, los datos y las trazas guardadas. En total son unos 260 MB con una réplica, así que cabe en una `t3.small` (2 GB). Para la prueba de carga se recomienda una `t3.medium`, porque k6 comparte la CPU.

Para escalar a 2 réplicas de Django (como se documenta en el ADR):

```bash
docker compose up -d --scale web=2
```

---

## Comandos útiles

```bash
# Ver estado
docker compose ps

# Reiniciar todo
docker compose restart

# Ver logs de un servicio
docker compose logs -f web

# Entrar a la shell de Django
docker compose exec web python manage.py shell

# Hacer backup de la base de datos
docker compose exec db pg_dump -U $POSTGRES_USER $POSTGRES_DB > backup.sql

# Detener y eliminar contenedores (los datos de PostgreSQL persisten en el volumen)
docker compose down
```

---

## Contrato de la API (OpenAPI)

- Archivo versionado: [docs/openapi.yaml](docs/openapi.yaml) (OpenAPI 3.0).
- En la aplicación: `/api/esquema/` (YAML) y `/api/docs/` (Swagger UI, sin CDN).
- Las pruebas de contrato validan cada respuesta real contra ese archivo, y la CI falla si el archivo no coincide con el código.

Después de cambiar la API, regenere el archivo:

```bash
DJANGO_DEBUG=True python manage.py spectacular --file docs/openapi.yaml --validate --fail-on-warn
```

---

## Integración y despliegue continuos

El workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) tiene cuatro jobs:

| Job | Cuándo | Qué hace |
|---|---|---|
| `analisis` | Push a `main` y pull requests | `ruff` (estilo, errores probables y reglas de seguridad) y `pip-audit` (vulnerabilidades conocidas en dependencias) |
| `pruebas` | Push a `main` y pull requests | `manage.py check`, migraciones al día, contrato OpenAPI al día y las pruebas contra PostgreSQL 15. El informe queda como artefacto `informe-pruebas` |
| `imagen` | Después de los dos anteriores | Construye la imagen, comprueba que no contiene el `.env`, genera el SBOM (Syft) y la analiza con Grype (falla con vulnerabilidades críticas o altas que tengan corrección). Desde `main` la publica en `ghcr.io/<dueño>/desempeno-estudiantil:<commit>` y `:latest` |
| `despliegue` | Manual (*Actions › CI › Run workflow*, marcando **desplegar**) | Copia por SSH `docker-compose.yml`, `nginx/`, `observabilidad/` y los scripts a la EC2, y despliega la imagen de ese commit |

El despliegue es manual porque la IP pública de la EC2 cambia en cada sesión de AWS Academy. Se indica en el campo **host** al lanzar el workflow.

### Configuración (una sola vez)

En GitHub, *Settings › Environments*, cree el entorno `aws-academy` con:

| Tipo | Nombre | Valor |
|---|---|---|
| Secreto | `EC2_SSH_KEY` | Contenido de la llave privada `.pem` del laboratorio (por ejemplo `labsuser.pem`) |
| Variable (opcional) | `EC2_USER` | `ubuntu` (Ubuntu) o `ec2-user` (Amazon Linux). Por defecto, `ubuntu` |
| Variable (opcional) | `EC2_DIRECTORIO` | Carpeta de la aplicación en la instancia. Por defecto, `desempeno-estudiantil` |

En la instancia EC2 (una vez por instancia), instale Docker (paso 1) y cree el `.env` con los secretos reales:

```bash
mkdir -p ~/desempeno-estudiantil && cd ~/desempeno-estudiantil
nano .env          # mismo contenido que .env.example, con valores propios
```

Los secretos viven solo en ese `.env`. No están en el repositorio, en la imagen ni en GitHub. La CI usa su token temporal (`GITHUB_TOKEN`) para que la EC2 descargue la imagen de GHCR, y se lo envía por la entrada estándar del SSH.

Para desplegar a mano, sin la CI, ejecute en la instancia:

```bash
WEB_IMAGE=ghcr.io/<dueño>/desempeno-estudiantil:<commit> ./scripts/desplegar.sh
docker compose exec web python manage.py cargar_datos_prueba   # solo la primera vez
```

### Análisis local (lo mismo que ejecuta la CI)

```bash
pip install -r requirements-dev.txt
ruff check .
pip-audit -r requirements.txt
./scripts/ejecutar_pruebas.sh
```

---

## Observabilidad (RA8)

- **Meta de servicio:** el 99 % de las consultas (perfil y tablero) deben responderse sin error 5xx y en 300 ms o menos, en ventanas de 5 minutos. Las reglas y alertas están en [observabilidad/prometheus/reglas.yml](observabilidad/prometheus/reglas.yml).
- **Registros:** JSON en `docker compose logs web` y `docker compose logs nginx`, con el mismo `request_id`. La respuesta lo devuelve en `X-Request-ID`, y la página de error 503 lo muestra al usuario.
- **Métricas:** Prometheus en `http://localhost:9090`, por túnel SSH.
- **Trazas:** Jaeger en `http://localhost:16686`, por túnel SSH. La cabecera `X-Trace-ID` identifica la traza de cada respuesta.
- **Salud:** `GET /salud/` comprueba la base de datos; la usan Docker, el despliegue y Prometheus.

```bash
# Túnel desde el equipo del grupo para abrir Prometheus y Jaeger
ssh -i labsuser.pem -L 9090:127.0.0.1:9090 -L 16686:127.0.0.1:16686 ubuntu@<IP-EC2>

# Seguir una solicitud a partir de su request_id
docker compose logs nginx web | grep <request_id>

# Fallo controlado: detiene PostgreSQL, sigue una solicitud y verifica la recuperación (≈ 4 min)
./scripts/fallo_controlado.sh
```

La evidencia queda en `pruebas/observabilidad/resultados/<fecha>-<commit>/resumen.md`. La [validación local](pruebas/observabilidad/resultados/validacion-local/resumen.md) pasó 20 de 20 comprobaciones. La decisión de usar Prometheus y Jaeger en lugar de CloudWatch, y el detalle del fallo controlado, están en la sección 8 del [ADR](ADR/ADR-001.md).

---

## Seguridad (RA9)

El modelo de amenazas, la amenaza principal y la prueba de su control, la revisión de consultas parametrizadas y dependencias, y el SBOM están en **[docs/seguridad.md](docs/seguridad.md)**.

- **Amenaza principal:** un estudiante intenta leer el expediente de otro cambiando el id. Todas las consultas pasan por `academics/permisos.py`; un expediente ajeno responde 404 igual que uno inexistente. La cubren 7 pruebas automatizadas, k6 bajo carga y un ataque sobre la app desplegada. Una prueba de mutación confirmó que, si se quita el control, fallan 5 pruebas.
- **Contenedor:** corre sin root (uid 10001), con el código en solo lectura, sin compilador ni `pip`, y sin `.env`. Usa Python 3.13 sobre Debian 13 (198 MB, sin vulnerabilidades críticas).
- **Configuración:** no arranca con una clave secreta conocida; cookies `HttpOnly` y `SameSite=Lax`; sesión de 8 horas; CSP, `X-Frame-Options: DENY`, `nosniff` y versión de Nginx oculta.
- **Red:** solo Nginx (puerto 80) se publica. Prometheus y Jaeger escuchan en `127.0.0.1`, y PostgreSQL solo en la red interna de Docker.
- **Dependencias:** `pip-audit` y Grype en la CI; SBOM CycloneDX en [docs/sbom/](docs/sbom/sbom-imagen.cdx.json) y en cada construcción.
- **Riesgos aceptados:** el sandbox usa HTTP (con TLS, `DJANGO_HTTPS=True` activa las protecciones) y no hay límite de intentos de ingreso.

```bash
./scripts/prueba_seguridad.sh   # ataca la app desplegada (26 comprobaciones, no modifica datos)
```

La [validación local](pruebas/seguridad/resultados/validacion-local/resumen.md) pasó los 26 controles. Antes encontró dos errores de despliegue, que se corrigieron.

---

## Pruebas automatizadas

Plan, datos de entrada y resultados esperados: [pruebas/PLAN_DE_PRUEBAS.md](pruebas/PLAN_DE_PRUEBAS.md).

```bash
# Informe de evidencia contra PostgreSQL (guarda pruebas/resultados/informe-<commit>.txt)
./scripts/ejecutar_pruebas.sh

# Ejecución rápida local, sin Docker
DB_ENGINE=sqlite python manage.py test academics
```

Incluye 61 casos: unitarios (reglas de promedio y umbral), de integración (caso de la ficha, corrección de nota, permisos y filtros del tablero), de la interfaz web y de contrato (cada respuesta real validada contra `docs/openapi.yaml`).

---

## Prueba de escalamiento (sección 7 del ADR)

**Objetivo:** p95 de las consultas (perfil y tablero) menor que 300 ms, con 0 % de errores y 0 fugas de datos.

**Ensayos:** dos niveles de demanda (20 y 100 usuarios virtuales) × dos configuraciones (1 y 2 réplicas de Django detrás de Nginx) = 4 ejecuciones de 5 minutos. Las cuatro usan la misma versión, los mismos datos iniciales y la misma mezcla: 90 % consultas y 10 % correcciones.

| Archivo | Qué hace |
|---|---|
| [pruebas/carga/carga.js](pruebas/carga/carga.js) | Script de k6. Cada usuario virtual abre una sesión de estudiante y otra de coordinación y reparte su trabajo así: 60 % perfil propio, 2 % intento de abrir un expediente ajeno (debe dar 404), 28 % tablero con un filtro al azar y 10 % corrección de nota. Mide la latencia por operación, los errores y las fugas de datos |
| [scripts/prueba_carga.sh](scripts/prueba_carga.sh) | Ejecuta las 4 corridas. En cada una restablece los datos, mide la CPU por contenedor, cuenta en el registro de Gunicorn las solicitudes de cada réplica y hace la comprobación funcional |
| `preparar_carga` | Comando de Django. Borra la base y genera estudiantes sintéticos con una semilla fija |
| `verificar_consistencia` | Comando de Django. Compara los promedios con un cálculo SQL independiente, el historial con las notas y las correcciones con las que recibió k6 |
| [scripts/resumen_carga.py](scripts/resumen_carga.py) | Arma la tabla de resultados (`resumen.md`) |

**Ejecución en la EC2.** Hace falta el repositorio clonado y la aplicación en marcha. **Borra los datos de la base** y al final vuelve a cargar los de la ficha.

```bash
BORRAR_DATOS=si ./scripts/prueba_carga.sh                        # configuración del ADR (≈ 25 min)
BORRAR_DATOS=si DURACION=30s NIVELES="5 20" ./scripts/prueba_carga.sh   # ensayo corto
```

Los resultados quedan en `pruebas/carga/resultados/<fecha>-<commit>/`. Ahí está `resumen.md`, con la tabla que pide la ficha (capacidad, carga, operaciones/s, p95, errores, CPU por réplica, solicitudes por réplica y comprobación funcional), y los archivos crudos de cada ejecución. k6 corre en un contenedor (`grafana/k6:0.54.0`), así que no hay que instalar nada más. Como corre en la misma instancia, su consumo de CPU se reporta aparte.

**Validación local:** en [pruebas/carga/resultados/validacion-local/](pruebas/carga/resultados/validacion-local/README.md) está el ensayo con el que se probó el script. Ese ensayo reveló que abrir una conexión a PostgreSQL por solicitud saturaba la base, lo que se corrigió con `CONN_MAX_AGE`.

---

## Estado del proyecto

- [x] ADR-001 documentado (decisión arquitectónica + C4 + atributos de calidad)
- [x] Diagramas de contexto, contenedores y secuencia
- [x] Docker Compose y archivos de despliegue
- [x] Estructura inicial Django (config + app academics con modelos)
- [x] Lógica de cálculo de promedios y rutas de fortalecimiento
- [x] Endpoints completos (perfil, correcciones, tablero)
- [x] Datos de prueba y fixtures (caso de la ficha, dos facultades y dos periodos)
- [x] Migraciones de la base de datos
- [x] Tablero con filtros (facultad, programa, cohorte, periodo) y consulta del perfil por fecha
- [x] Pruebas unitarias, de integración y de contrato
- [x] Interfaz web (plantillas Django + Chart.js)
- [x] Contrato OpenAPI publicado (`docs/openapi.yaml`, `/api/docs/`)
- [x] CI (pruebas, análisis, imagen y despliegue)
- [x] Script de la prueba de escalamiento (k6) validado localmente
- [x] Observabilidad: registros, métricas, trazas, SLO y fallo controlado validado localmente
- [x] Seguridad: modelo de amenazas, controles probados, contenedor sin root, SBOM y escaneo en la CI
- [ ] Ejecución oficial de la prueba de escalamiento en EC2 y conclusión en el ADR
- [ ] Ejecución del fallo controlado y de la prueba de seguridad en EC2 (evidencia para la sustentación)

---

## Contacto

Aura Milena Alba Suarez — `amalbas@udistrital.edu.co`  
Luis Daniel Lavado Carreno — `ldlavadoc@udistrital.edu.co`
