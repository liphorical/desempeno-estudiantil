# Validación local del script de carga (no reemplaza las mediciones en EC2)

Estos dos ensayos se hicieron en un equipo de desarrollo (8 núcleos) para comprobar que `scripts/prueba_carga.sh` funciona de punta a punta antes de ejecutarlo en AWS Academy. Usaron 30 s por ejecución, 5 y 20 usuarios virtuales y 200 estudiantes sintéticos. El generador k6 y otros contenedores compartían la CPU, así que **las cifras sirven para comparar, no como resultado oficial**. Los resultados oficiales se toman en la EC2 con la configuración del ADR (20 y 100 usuarios, 5 minutos cada ejecución).

Ambos ensayos corrieron sobre `f2a1d39` con cambios aún sin commit. El segundo agrega `CONN_MAX_AGE`, que entró en el commit siguiente.

## Hallazgo: una conexión nueva a PostgreSQL por solicitud

En el primer ensayo, PostgreSQL consumía entre 1,3 y 2,7 núcleos, y al pasar de 5 a 20 usuarios el rendimiento bajaba en vez de estancarse. Las mediciones mostraron lo siguiente:

- Una solicitud de perfil ejecuta 7 consultas SQL y una de tablero 5. La consulta del tablero tarda 8 ms y usa el índice único de `(estudiante, asignatura, periodo, intento)` para encontrar el último intento (`EXPLAIN ANALYZE`).
- Django usaba `CONN_MAX_AGE = 0`, su valor por defecto: abría y cerraba una conexión en cada solicitud. **Abrir una conexión cuesta ~9,7 ms** (proceso nuevo en PostgreSQL y autenticación SCRAM), más del doble del cálculo de un perfil (~4,4 ms).

Con conexiones persistentes (`CONN_MAX_AGE = 60` y `CONN_HEALTH_CHECKS`):

| Configuración | Carga | Antes: op/s · p95 consultas | Después: op/s · p95 consultas |
|---|---|---|---|
| 1 réplica | 5 VU | 66,8 · 87,3 ms | 165,5 · 37,6 ms |
| 1 réplica | 20 VU | 48,0 · 347,5 ms (no cumple el SLO) | 114,8 · 152,9 ms |
| 2 réplicas | 5 VU | 74,3 · 86,6 ms | 196,6 · 44,7 ms |
| 2 réplicas | 20 VU | 70,6 · 373,8 ms (no cumple el SLO) | 177,9 · 155,6 ms |

En todas las ejecuciones hubo 0 % de errores y 0 fugas de datos, y la comprobación funcional fue correcta. Las dos réplicas atendieron cantidades casi iguales de solicitudes.

Después del cambio, una réplica llega a ~300 % de CPU, el tope de sus 3 workers de Gunicorn. El recurso limitante pasa de PostgreSQL a la CPU de la aplicación, y por eso la segunda réplica mejora el rendimiento en un 55 % con 20 usuarios.
