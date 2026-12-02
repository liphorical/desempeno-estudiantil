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
- **Stack:** Django 5.2 LTS (Python 3.12) + PostgreSQL 15 + Chart.js 4.4.1 (incluido en `academics/static`, licencia MIT) + Nginx.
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
DJANGO_SECRET_KEY=cambia-esta-clave-secreta-larga-y-aleatoria
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=*
DEMO_PASSWORD=cambia_esta_password_demo
```

> **Importante:** nunca subas el archivo `.env` al repositorio. Ya está en `.gitignore`.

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

| Servicio     | Descripción                              | Puerto interno |
|--------------|------------------------------------------|----------------|
| `nginx`      | Proxy inverso y balanceador              | 80             |
| `web`        | Aplicación Django (puede escalarse)     | 8000           |
| `db`         | PostgreSQL 15                            | 5432           |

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
python manage.py spectacular --file docs/openapi.yaml --validate --fail-on-warn
```

---

## Integración y despliegue continuos

El workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) tiene cuatro jobs:

| Job | Cuándo | Qué hace |
|---|---|---|
| `analisis` | Push a `main` y pull requests | `ruff` (estilo, errores probables y reglas de seguridad) y `pip-audit` (vulnerabilidades conocidas en dependencias) |
| `pruebas` | Push a `main` y pull requests | `manage.py check`, migraciones al día, contrato OpenAPI al día y las pruebas contra PostgreSQL 15. El informe queda como artefacto `informe-pruebas` |
| `imagen` | Después de los dos anteriores | Construye la imagen y comprueba que no contiene el `.env`. Desde `main` la publica en `ghcr.io/<dueño>/desempeno-estudiantil:<commit>` y `:latest` |
| `despliegue` | Manual (*Actions › CI › Run workflow*, marcando **desplegar**) | Copia por SSH `docker-compose.yml`, `nginx/` y `scripts/desplegar.sh` a la EC2 y despliega la imagen de ese commit |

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

## Seguridad y buenas prácticas

- Las credenciales **nunca** van en el código ni en la imagen Docker.
- Solo se expone el puerto 80. PostgreSQL no es accesible desde fuera.
- Cada estudiante solo puede ver su propio expediente (filtro por `request.user`).
- Todas las correcciones de notas quedan auditadas (usuario + fecha + motivo).
- En el Sandbox de AWS Academy se usa HTTP. Para producción real se recomienda habilitar HTTPS (certificado + Nginx).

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

## Pruebas de carga (sección 7 del ADR)

El ADR incluye un plan de verificación con SLO de **p95 < 300 ms** y 0 % de errores de autorización.  
Las pruebas se realizan sobre la misma instancia EC2 con 1 y 2 réplicas de Django.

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
- [ ] Pruebas de carga en EC2

---

## Contacto

Aura Milena Alba Suarez — `amalbas@udistrital.edu.co`  
Luis Daniel Lavado Carreno — `ldlavadoc@udistrital.edu.co`
