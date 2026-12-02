# Plan de pruebas — Desempeño estudiantil (Grupo 2)

Este plan cubre las pruebas unitarias, de integración, de la interfaz web, de observabilidad, de seguridad y de contrato. La prueba de escalamiento en AWS Academy se documenta en la sección 7 del [ADR-001](../ADR/ADR-001.md), y sus scripts están en [pruebas/carga/](carga/carga.js) y [scripts/prueba_carga.sh](../scripts/prueba_carga.sh). Los comandos que la preparan y verifican tienen sus propias pruebas en [`test_carga.py`](../academics/tests/test_carga.py).

## Cómo ejecutarlas

| Qué | Comando | Base de datos |
|---|---|---|
| Informe de evidencia (versión presentada) | `./scripts/ejecutar_pruebas.sh` | PostgreSQL en Docker, creada con las migraciones del proyecto |
| Ejecución rápida durante el desarrollo | `DB_ENGINE=sqlite python manage.py test academics` | SQLite temporal |
| CI (cada push y pull request) | Job `pruebas` de [ci.yml](../.github/workflows/ci.yml) | PostgreSQL 15 (servicio de GitHub Actions); el informe queda como artefacto |

El script guarda el informe en `pruebas/resultados/informe-<commit>.txt`. Ese informe incluye el nombre de cada caso, su resultado y la versión de Git evaluada. Antes de la sustentación hay que volver a ejecutarlo sobre el commit que se presente.

**Preparación de datos:** cada prueba de integración y de contrato parte de una base vacía. Sobre ella se aplican las migraciones y se ejecuta `cargar_datos_prueba`, el mismo comando que se usa en el despliegue. Como Django revierte la transacción al terminar cada prueba, todas empiezan desde el mismo estado inicial.

## Datos de entrada

Los datos están en [`academics/fixtures/datos_prueba.json`](../academics/fixtures/datos_prueba.json). Corresponden a dos periodos (2024-1 y 2024-2), dos facultades y tres programas. El umbral de refuerzo es 3,2.

| Estudiante | Programa / facultad | Notas definitivas que cuentan | Otros registros |
|---|---|---|---|
| Ana (`estudiante1`) | Sistemas / Ingeniería, cohorte 2024-1 | Álgebra 2,0 (2 cr), Cálculo 3,5 (4 cr), Prog. Básica 4,0 (3 cr), POO 4,5 (2 cr) | Comunicación: pendiente |
| Bruno (`estudiante2`) | Lic. Matemáticas / Ciencias y Educación, cohorte 2024-1 | Cálculo 3,8 (intento 2), Prog. Básica 3,0 | Cálculo 2,5 (intento 1); Álgebra retirada |
| Camila (`estudiante3`) | Industrial / Ingeniería, cohorte 2024-2 | Cálculo 4,6, Prog. Básica 2,2 | — |

## Pruebas unitarias — [`test_reglas.py`](../academics/tests/test_reglas.py)

Cada regla se prueba por separado, sin base de datos y con valores que se pueden comprobar a mano.

| Requisito | Caso | Entrada | Esperado |
|---|---|---|---|
| RN-01 promedio ponderado | `test_caso_ficha_matematicas` | 2,0×2 cr + 3,5×4 cr | 3,0 |
| RN-01 | `test_caso_ficha_programacion` | 4,0×3 cr + 4,5×2 cr | 4,2 |
| RN-01 | `test_correccion_del_adr` | 4,0×2 cr + 3,5×4 cr | 3,6667 |
| RN-01 (límite) | `test_sin_notas_devuelve_none` | sin notas | sin promedio |
| RN-05 umbral (menor) | `test_promedio_inferior_a_3_2_requiere_refuerzo_nivel_1` | 3,0 | refuerzo, nivel 1 |
| RN-05 umbral (igual) | `test_promedio_igual_a_3_2_no_requiere_refuerzo` | 3,2 | sin refuerzo |
| RN-05 umbral (mayor) | `test_promedio_superior_a_3_2_no_requiere_refuerzo` | 3,21 | sin refuerzo |
| RN-06 redondeo | `test_redondeo_no_afecta_la_comparacion` | 3,195 | se muestra 3,20 y sí requiere refuerzo |
| RN-08 niveles | `test_promedio_menor_a_2_5_es_nivel_2`, `test_promedio_igual_a_2_5_es_nivel_1` | 2,2 / 2,5 | nivel 2 / nivel 1 |
| RN-07 fortaleza | `test_promedio_4_0_es_fortaleza`, `test_promedio_4_2_es_fortaleza` | 4,0 / 4,2 | fortaleza |
| RN-04 sin notas | `test_area_sin_notas_deja_constancia` | sin promedio | mensaje de constancia |
| RN-02 / RN-03 | `UltimoIntentoTests` (3 casos) | intentos, retiros y pendientes | solo cuenta el último intento definitivo |

## Pruebas de integración — [`test_integracion.py`](../academics/tests/test_integracion.py)

Recorren la API por HTTP con autenticación Basic, sobre la base inicializada con las migraciones del proyecto.

| Requisito (ficha / ADR) | Caso | Esperado |
|---|---|---|
| Prueba de la ficha: el perfil destaca Programación y explica la ruta de Matemáticas | `test_perfil_destaca_programacion_y_explica_ruta_de_matematicas` | Matemáticas 3,0 con ruta nivel 1, las 2 notas usadas y la regla aplicada; Programación 4,2 como fortaleza |
| Áreas sin notas definitivas (RN-04) | `test_area_sin_notas_definitivas_deja_constancia` | Humanidades sin promedio, con constancia |
| Desempeño por periodo | `test_desempeno_por_periodo` | 2024-1 = 3,2; 2024-2 = 3,8333 |
| Repeticiones (RN-02) | `test_repeticion_cuenta_el_ultimo_intento_y_muestra_el_anterior` | Bruno: Matemáticas 3,8; el intento anterior 2,5 aparece como evidencia |
| Caso de integración: corregir una nota y consultar perfil y tablero | `test_correccion_se_refleja_de_inmediato_en_perfil_y_tablero` | Respuesta 200; en la base, nota 4,0 y un registro de historial; perfil 3,67 sin refuerzo; tablero 3,67 |
| Recuperar la recomendación anterior (ADR 4.3) | `test_recupera_la_recomendacion_anterior_a_la_correccion` | Con `?fecha=` de ayer: Matemáticas 3,0, ruta nivel 1, versión de regla 1 |
| Idempotencia de la corrección | `test_reenviar_la_misma_correccion_no_duplica_historial` | 200 y luego 400; un solo registro de historial |
| Permisos: segunda cuenta de estudiante | `test_estudiante_no_ve_expediente_ajeno`, `test_estudiante_ve_solo_lo_propio` | 404 al pedir un expediente ajeno; solo ve sus propias calificaciones |
| Permisos de coordinación | `test_coordinacion_puede_ver_cualquier_expediente`, `test_estudiante_no_accede_al_tablero`, `test_estudiante_no_puede_corregir` | Coordinación accede; el estudiante recibe 403 |
| Filtros del tablero | `TableroTests` (6 casos) | Promedios, estudiantes y notas calculados a mano para cada filtro: facultad, programa, cohorte, periodo, sin resultados y valor inválido |
| La misma carga da el mismo resultado | `test_recargar_datos_deja_el_mismo_resultado` | Perfil idéntico tras volver a cargar los datos |

Valores esperados del tablero (último intento definitivo, ponderado por créditos):

| Filtro | Matemáticas (prom. / estudiantes / notas) | Programación |
|---|---|---|
| Ninguno | 51,6 / 14 = 3,686 / 3 / 4 | 36,6 / 11 = 3,327 / 3 / 4 |
| Facultad 1 (Ingeniería) | 36,4 / 10 = 3,64 / 2 / 3 | 27,6 / 8 = 3,45 / 2 / 3 |
| Facultad 2 (Ciencias) | 3,8 / 1 / 1 | 3,0 / 1 / 1 |
| Programa 1 (Sistemas) | 3,0 / 1 / 2 | 4,2 / 1 / 2 |
| Periodo 2024-1 | 2,0 / 1 / 1 | 3,5 / 2 / 2 |

## Pruebas de la interfaz web — [`test_web.py`](../academics/tests/test_web.py)

Recorren las páginas con sesión de Django, como lo hace el navegador.

| Requisito | Caso | Esperado |
|---|---|---|
| Ingreso y redirección por rol | `test_sin_sesion_redirige_al_ingreso`, `test_formulario_de_ingreso`, `test_inicio_redirige_segun_rol`, `test_cerrar_sesion` | Sin sesión se redirige al ingreso; el estudiante va a su perfil y la coordinación al tablero |
| Prueba de la ficha en la interfaz | `test_perfil_muestra_el_caso_de_la_ficha` | Programación aparece como fortaleza; Matemáticas con ruta nivel 1, la regla y las notas 2,0 (2 cr) y 3,5 (4 cr); constancia en Humanidades |
| Acceso exclusivo (segunda cuenta) | `test_estudiante_no_abre_expediente_ajeno_ni_tablero`, `test_estudiante_no_puede_corregir` | 404 al pedir un expediente ajeno; 403 en el tablero y en la corrección |
| Filtros por facultad y programa | `test_tablero_filtra_por_facultad_y_programa`, `test_tablero_ignora_filtros_invalidos` | Solo aparecen los estudiantes y las notas del grupo filtrado |
| Corrección en la aplicación | `test_coordinacion_corrige_y_el_perfil_cambia`, `test_correccion_invalida` | Matemáticas pasa a 3,67 sin refuerzo; el historial muestra "antes 2,0"; repetir la corrección no duplica el registro |
| Recomendación anterior | `test_perfil_en_fecha_anterior` | Con una fecha anterior a la corrección vuelve a 3,0; no se permite corregir sobre la vista histórica |

## Pruebas de observabilidad — [`test_observabilidad.py`](../academics/tests/test_observabilidad.py)

| Caso | Qué verifica |
|---|---|
| `test_genera_request_id_si_no_llega`, `test_conserva_el_request_id_de_nginx` | Cada respuesta lleva `X-Request-ID`: el de Nginx o uno generado |
| `test_registro_de_la_solicitud_lleva_request_id_y_datos` | La línea JSON de cada solicitud incluye `request_id`, ruta, estado, duración y usuario |
| `test_correccion_registrada_sin_valores_de_nota` | Las correcciones se registran sin las notas (dato personal) |
| `test_metricas_por_ruta_y_clase`, `test_metricas_no_crean_una_serie_por_id` | `/metrics` expone solicitudes y latencia por patrón de ruta, no por id |
| `test_salud`, `test_salud_con_base_caida` | `/salud/` responde 200, o 503 si la base no responde |
| `test_api_responde_503_con_request_id`, `test_web_muestra_pagina_503_con_codigo` | Con la base caída: 503 con el código de la solicitud, registro del error y métrica de errores de base de datos |

El fallo controlado con la pila completa (Prometheus, Jaeger y PostgreSQL detenido de verdad) está en [`scripts/fallo_controlado.sh`](../scripts/fallo_controlado.sh), y su evidencia en [observabilidad/resultados](observabilidad/resultados/validacion-local/resumen.md).

## Pruebas de seguridad — [`test_seguridad.py`](../academics/tests/test_seguridad.py)

Amenazas y controles en [docs/seguridad.md](../docs/seguridad.md).

| Amenaza | Caso | Esperado |
|---|---|---|
| A1 Expediente ajeno (principal) | `test_enumeracion_por_la_api`, `test_enumeracion_por_la_web` | Al enumerar todos los ids, solo el propio responde 200; el 404 de un id existente es idéntico al de uno inexistente |
| A2 Privilegios | `test_estudiante_no_modifica_notas_ni_entra_al_admin` | 403 al corregir; el admin redirige al ingreso |
| A3 CSRF | `test_formulario_web_sin_token`, `test_api_con_sesion_sin_token` | 403 y la nota no cambia |
| A4 Inyección SQL | `test_filtro_cohorte_del_tablero`, `test_parametros_numericos_y_de_fecha_rechazan_texto`, `test_motivo_se_guarda_literal` | Sin datos extra; 400 en parámetros numéricos y de fecha; el texto se guarda literal |
| A5 Fuga de información | `test_cookies_de_sesion_y_csrf_no_accesibles_desde_javascript`, `test_cabeceras_de_django`, `test_error_no_revela_detalles` | Cookies `HttpOnly`/`SameSite=Lax`/8 h, `X-Frame-Options: DENY`, sin trazas en errores |
| A6 Clave secreta | `test_rechaza_claves_publicas_cortas_o_vacias`, `test_acepta_clave_aleatoria_y_modo_desarrollo` | No arranca en producción con una clave vacía, corta o publicada |

La prueba sobre la aplicación desplegada es [`scripts/prueba_seguridad.sh`](../scripts/prueba_seguridad.sh), con 26 comprobaciones. Para comprobar que A1 está bien cubierta, se quitó a propósito la condición del control y fallaron 5 pruebas en 4 archivos.

## Pruebas de contrato — [`test_contrato.py`](../academics/tests/test_contrato.py)

El contrato es [`docs/openapi.yaml`](../docs/openapi.yaml), generado desde el código con drf-spectacular.

| Caso | Qué verifica |
|---|---|
| `test_docs_openapi_coincide_con_el_codigo` | El archivo publicado es idéntico al esquema que genera el código. Si alguien cambia la API sin regenerarlo, la prueba falla |
| `test_el_contrato_declara_las_tres_operaciones` | Perfil (GET), tablero (GET) y corrección (PATCH) |
| `test_perfil_de_cada_estudiante`, `test_perfil_en_fecha_y_de_coordinacion` | Las respuestas 200 del perfil cumplen el esquema `Perfil` |
| `test_tablero_con_y_sin_filtros` | Las respuestas 200 del tablero, con cada filtro, cumplen `Tablero` |
| `test_correccion` | La respuesta de la corrección cumple `Calificacion` |
| `test_errores_declarados` | Los errores 400, 401, 403 y 404 están declarados en el contrato y cumplen su esquema |
| `test_detecta_campo_faltante_extra_y_tipo` | El validador rechaza un campo faltante, un campo no declarado, un tipo incorrecto, un null no permitido y un valor fuera del enum |

El validador revisa tipos, campos obligatorios, nulos, enums, patrones y límites, y rechaza los campos que el contrato no declara. Para comprobar que detecta cambios, se renombró a propósito `observacion` a `observaciones` en la respuesta. La prueba falló e indicó el campo faltante y el campo sobrante.

## Resultados

| Versión | Informe | Resultado |
|---|---|---|
| `e3b8b5c` | [informe-e3b8b5c.txt](resultados/informe-e3b8b5c.txt) | 45 de 45 casos OK (PostgreSQL) |
| `981c85d` | [informe-981c85d.txt](resultados/informe-981c85d.txt) | 57 de 57 casos OK (PostgreSQL), con la interfaz web |
| `53ba5b8` | [informe-53ba5b8.txt](resultados/informe-53ba5b8.txt) | 61 de 61 casos OK (PostgreSQL, Django 5.2), con el contrato OpenAPI |
| `0dae046` | [informe-0dae046.txt](resultados/informe-0dae046.txt) | 78 de 78 casos OK (PostgreSQL), con observabilidad y comandos de la prueba de carga |
| `ca70a08` | [informe-ca70a08.txt](resultados/informe-ca70a08.txt) | 91 de 91 casos OK (PostgreSQL, Python 3.13, imagen sin root), con pruebas de seguridad |

Para comprobar que las pruebas detectan errores, se introdujeron dos fallos a propósito:

- Cambiar `<` por `<=` en el umbral de refuerzo hace fallar `test_promedio_igual_a_3_2_no_requiere_refuerzo`.
- Ignorar el filtro de facultad hace fallar `test_filtro_facultad` y `test_filtro_sin_resultados`.
