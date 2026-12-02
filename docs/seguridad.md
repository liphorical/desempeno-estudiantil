# Seguridad — Desempeño estudiantil (RA9)

Este documento cubre lo que pide la ficha para RA9: las amenazas identificadas con sus controles, la amenaza principal y la prueba de su control, la revisión de las consultas parametrizadas y de las dependencias, y el inventario de componentes (SBOM).

## 1. Qué se protege

- **Expedientes académicos** (notas, intentos, retiros y rutas de fortalecimiento). Son datos personales de estudiantes: solo el titular y la coordinación deben verlos.
- **Integridad de las notas.** Solo la coordinación puede corregirlas, y cada corrección queda auditada.
- **Credenciales y secretos:** contraseñas, `DJANGO_SECRET_KEY` (firma las sesiones) y la clave de PostgreSQL.

Actores de amenaza considerados: un estudiante autenticado y curioso, un sitio malicioso que visita alguien con la sesión abierta y un atacante en la red del sandbox (HTTP sin cifrar).

## 2. Amenazas y controles

| Id | Amenaza (STRIDE) | Control | Cómo se prueba | Riesgo residual |
|---|---|---|---|---|
| **A1** | **Un estudiante lee el expediente de otro cambiando el id en la URL (IDOR; divulgación de información)** | Toda consulta de expediente pasa por `permisos.estudiante_visible`, compartida por la API y la web. Un estudiante solo obtiene el suyo, y cualquier otro id responde 404 igual que uno inexistente | 7 pruebas automatizadas, k6 bajo carga (`fugas_de_datos`) y `scripts/prueba_seguridad.sh` sobre la app desplegada. Detalle en la sección 3 | Bajo |
| A2 | Un estudiante corrige notas o entra al tablero o al admin (elevación de privilegios) | Permisos por rol (`is_staff`) en cada vista; el admin exige staff | `test_estudiante_no_puede_corregir`, `test_estudiante_no_modifica_notas_ni_entra_al_admin` y el script (403/302) | Bajo |
| A3 | Un sitio malicioso corrige notas con la sesión abierta de la coordinación (CSRF; manipulación) | Token CSRF en formularios y en la API con sesión; cookies `SameSite=Lax` y `HttpOnly` | `CSRFTests` (cliente con verificación CSRF) y el script (403 sin token) | Bajo |
| A4 | Inyección SQL en filtros o parámetros (manipulación) | Solo el ORM con parámetros; los parámetros numéricos y de fecha se validan (400). Sección 4 | `InyeccionSQLTests` y el script | Bajo |
| A5 | Fuga de información por errores, métricas o cabeceras (divulgación) | `DEBUG=False`; `/metrics` bloqueado en Nginx; versión de Nginx oculta; CSP, `X-Frame-Options: DENY`, `nosniff`; los registros no guardan notas | `test_error_no_revela_detalles`, `test_correccion_registrada_sin_valores_de_nota` y el script | Bajo |
| A6 | Ejecutar la app con una clave secreta conocida o como root (falsificación de sesiones; elevación de privilegios) | Django no arranca en producción con una clave vacía, corta o publicada en el repo; contenedor sin root (uid 10001), código de solo lectura, sin compilador ni `pip`; el `.env` queda fuera de la imagen | `ClaveSecretaTests`, el paso de la CI que busca `.env` en la imagen y el script (uid, escritura, gcc, arranque rechazado) | Bajo |
| A7 | Robo de sesión o contraseñas por la red: el sandbox usa HTTP (divulgación) | **Pendiente:** con un certificado en Nginx, `DJANGO_HTTPS=True` activa cookies `Secure`, redirección y HSTS. `check --deploy` solo advierte esto | `python manage.py check --deploy` (4 advertencias, todas de HTTPS) | **Alto en el sandbox.** Aceptado por las restricciones de AWS Academy (ADR 2.2); en producción se exige TLS |
| A8 | Adivinar contraseñas por fuerza bruta en el ingreso (falsificación de identidad) | PBKDF2 con 1 000 000 de iteraciones (~0,5 s por intento) y validadores de contraseña de Django | — | **Medio.** No hay límite de intentos. Se recomienda limitar por IP en Nginx (`limit_req`) o usar `django-axes` |
| A9 | Dependencias o imagen base con vulnerabilidades conocidas | `pip-audit` y Grype en la CI (fallan con vulnerabilidades altas que ya tienen corrección); SBOM en cada construcción | Jobs `analisis` e `imagen` de la CI. Sección 5 | Medio: hay CVE de Debian sin corrección publicada (sección 5) |

## 3. Amenaza principal: acceso a expedientes ajenos (A1)

**Por qué es la principal.** Es la más probable, porque cualquier estudiante tiene cuenta y los ids son números consecutivos. También tiene el mayor impacto, porque expondría notas de otras personas. Y la ficha la pide explícitamente: "comprobar el acceso exclusivo al expediente propio".

**Control.** [`academics/permisos.py`](../academics/permisos.py) concentra la regla en una sola función, que usan la API (`/api/perfil/?estudiante_id=`) y la web (`/perfil/?estudiante=`):

- Un estudiante solo recibe su propio expediente. Cualquier otro id responde **404 con el mismo cuerpo que un id inexistente**, para no revelar qué expedientes existen.
- La coordinación (`is_staff`) puede abrir cualquiera.
- El tablero solo entrega agregados, sin nombres, a la coordinación.

**Pruebas del control.**

| Prueba | Qué hace |
|---|---|
| `test_enumeracion_por_la_api` | `estudiante2` pide los ids de 0 al último + 4: solo el propio responde 200, y los 404 de un id existente y de uno inexistente son idénticos |
| `test_enumeracion_por_la_web` | Lo mismo por la interfaz web |
| `test_estudiante_no_ve_expediente_ajeno`, `test_estudiante_ve_solo_lo_propio`, `test_coordinacion_puede_ver_cualquier_expediente`, `test_estudiante_no_abre_expediente_ajeno_ni_tablero`, `test_errores_declarados` | Casos puntuales en las pruebas de integración, web y contrato (incluido que la coordinación sí puede abrirlos) |
| Prueba de carga (k6) | El 2 % de las solicitudes intenta abrir un expediente ajeno, y cada respuesta de perfil se compara con la sesión. Resultado: 0 fugas en todas las ejecuciones |
| `scripts/prueba_seguridad.sh` | Ataca la aplicación desplegada: enumera los ids 0–40 por la API y por la web con `estudiante1` |
| **Prueba de mutación** | Se quitó a propósito la condición `is_staff` de `estudiante_visible` y fallaron **5 pruebas en 4 archivos** distintos. Las pruebas detectan si el control desaparece |

## 4. Consultas parametrizadas

Revisión hecha con `grep -rnE "\.raw\(|\.extra\(|RawSQL|cursor\.execute" academics config` y con la regla `S608` de ruff (bandit), que corre en la CI:

| Ubicación | Consulta | ¿Recibe datos del usuario? |
|---|---|---|
| `academics/observabilidad.py` (`/salud/`) | `SELECT 1` | No: texto fijo |
| `academics/management/commands/verificar_consistencia.py` | `SQL_PROMEDIOS` (cálculo de control de la prueba de carga) | No: texto fijo, sin parámetros |
| Todo lo demás | ORM de Django (`filter`, `annotate`, `Subquery`, ...) | Sí, siempre como parámetros de psycopg2 |

Los filtros que vienen de la URL se validan antes de llegar al ORM: `facultad`, `programa`, `periodo` y `estudiante_id` deben ser enteros, y `fecha` debe tener formato de fecha; si no, la respuesta es 400. `cohorte`, el único filtro de texto, llega al ORM como parámetro. En las pruebas, una inyección como `2024-1' OR '1'='1` devuelve 0 estudiantes y la tabla sigue intacta.

## 5. Dependencias e inventario de componentes (SBOM)

- **Dependencias de Python:** `pip-audit -r requirements.txt` corre en cada push. En esta revisión encontró 12 avisos (9 de Django 5.1.15, que ya no tiene soporte, y 3 de DRF 3.17.2), que se corrigieron actualizando a Django 5.2 LTS y DRF 3.18. Hoy no reporta ninguno.
- **SBOM:** [`docs/sbom/sbom-imagen.cdx.json`](sbom/sbom-imagen.cdx.json), en formato CycloneDX, generado con Syft desde la imagen construida. La CI lo regenera en cada construcción y lo guarda como artefacto `sbom-y-vulnerabilidades`.
- **Imagen:** Grype analiza el SBOM. La CI falla si hay vulnerabilidades críticas o altas **con corrección disponible**; las que no tienen corrección quedan en el reporte.

Resultado de la imagen (Grype v0.86.1, diciembre de 2026). La base se eligió comparando tres opciones con la misma aplicación:

| Imagen base | Tamaño | Críticas | Altas (con corrección + sin) | Medias (con + sin) | Total |
|---|---|---|---|---|---|
| `python:3.12-slim-bookworm` (anterior, sin `pip`) | 203 MB | 0 + 2 | **1** + 8 | 12 + 16 | 122 |
| `python:3.13-slim-bookworm` | 200 MB | 0 + 2 | 0 + 8 | 4 + 16 | 101 |
| **`python:3.13-slim-trixie` (adoptada)** | **198 MB** | **0 + 0** | **0 + 6** | 4 + 6 | **78** |

Además, la imagen dejó de incluir `gcc`, `libpq-dev` y `pip`: pasó de 393 MB a 198 MB y de 156 a 131 componentes en el SBOM (87 de Debian, 42 de Python). En la imagen adoptada:

- **6 altas sin corrección**, todas en `libc6` y `libc-bin` (CVE-2025-15281, CVE-2026-0861 y CVE-2026-0915). Debian aún no publica la corrección. Se aceptan: la app no expone funciones de libc a entradas del usuario más allá del uso normal de Python. Se revisan en cada construcción de la CI.
- **4 medias de Python 3.13.18**, corregidas solo en la 3.15 (aún sin publicar). Se tomará la siguiente versión 3.13 con la corrección cuando exista.
- **Ningún paquete de Python con vulnerabilidades conocidas.**

**Licencias.** Las dependencias de Python tienen licencias permisivas (BSD, MIT, Apache 2.0, PSF). Django y DRF son BSD; Chart.js 4.4.1, incluido en `academics/static`, es MIT ([licencia](../academics/static/academics/vendor/LICENSE-chartjs.md)). Ninguna obliga a publicar el código del proyecto.

## 6. Cómo verificarlo

```bash
python manage.py test academics.tests.test_seguridad   # pruebas automatizadas
./scripts/prueba_seguridad.sh                           # ataque a la app desplegada (no modifica datos)
docker compose run --rm web python manage.py check --deploy
pip-audit -r requirements.txt
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock anchore/grype:v0.86.1 docker:<imagen> --only-fixed
```
