# Prueba de controles de seguridad — versión `27b45f7`

- Fecha: 2026-12-02T05:24:39+00:00 · aplicación: http://localhost
- Amenazas: ver [docs/seguridad.md](../../../../docs/seguridad.md). A1 es la amenaza principal (acceso a expedientes ajenos).
- Cuenta atacante: `estudiante1` (id 1); ids probados: 0 a 40.

| Amenaza | Prueba | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| A1 | API: ids 0–40 con respuesta 200 (estudiante1) |  1 |  1 | OK |
| A1 | Web: ids 0–40 con respuesta 200 (estudiante1) |  1 |  1 | OK |
| A1 | El 404 de un expediente ajeno es igual al de uno inexistente | iguales | iguales | OK |
| A1 | Sin sesión: /api/perfil/ | 401 | 401 | OK |
| A2 | Estudiante: tablero de coordinación (API) | 403 | 403 | OK |
| A2 | Estudiante: tablero de coordinación (web) | 403 | 403 | OK |
| A2 | Estudiante: corregir una nota (API, con token CSRF) | 403 | 403 | OK |
| A2 | Estudiante: panel /admin/ (redirige al ingreso) | 302 | 302 | OK |
| A3 | Coordinación sin token CSRF: corregir por la web | 403 | 403 | OK |
| A3 | Coordinación sin token CSRF: corregir por la API | 403 | 403 | OK |
| A4 | Tablero con cohorte=2024-1' OR '1'='1 | {'estudiantes': 0, 'cantidad_notas': 0} | {'estudiantes': 0, 'cantidad_notas': 0} | OK |
| A4 | Tablero con facultad=1 OR 1=1 | 400 | 400 | OK |
| A4 | Perfil con estudiante_id=1 OR 1=1 | 400 | 400 | OK |
| A5 | /metrics desde fuera de la red interna | 404 | 404 | OK |
| A5 | Cabecera Content-Security-Policy | sí | sí | OK |
| A5 | Cabecera X-Frame-Options: DENY | sí | sí | OK |
| A5 | Cabecera X-Content-Type-Options: nosniff | sí | sí | OK |
| A5 | Versión de Nginx oculta (Server) | nginx | nginx | OK |
| A5 | Cookie CSRF con HttpOnly y SameSite=Lax | sí | sí | OK |
| A5 | Página 404 sin trazas ni configuración | sí | sí | OK |
| A6 | Proceso de la aplicación sin privilegios (uid) | 10001 | 10001 | OK |
| A6 | Código de la aplicación de solo lectura | denegado | denegado | OK |
| A6 | Sin compilador en la imagen | ausente | ausente | OK |
| A6 | Sin .env dentro de la imagen | ausente | ausente | OK |
| A6 | Django rechaza arrancar con la clave del repositorio | rechaza | rechaza | OK |
| A6 | Servicios publicados hacia afuera (los demás solo en 127.0.0.1 o red interna) | nginx | nginx | OK |
