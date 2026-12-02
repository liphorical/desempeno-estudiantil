// Prueba de escalamiento (ADR-001, sección 7) con k6.
//
// Mezcla de operaciones por iteración (90 % consultas / 10 % escrituras):
//   60 %  GET  /api/perfil/                     estudiante consulta su perfil
//    2 %  GET  /api/perfil/?estudiante_id=<otro> estudiante intenta abrir un expediente ajeno (debe dar 404)
//   28 %  GET  /api/tablero/?<filtro>           coordinación consulta el tablero con un filtro al azar
//   10 %  PATCH /api/calificaciones/<id>/       coordinación corrige una nota
//
// Cada usuario virtual (VU) abre dos sesiones (estudiante y coordinación) una sola
// vez y las reutiliza, como un navegador. No se usa HTTP Basic: Django calcularía
// el hash PBKDF2 de la contraseña en cada petición y la prueba mediría eso.
//
// Objetivo (SLO): p95 de las consultas < 300 ms, 0 % de errores y 0 fugas de datos.
// Variables: BASE_URL, VUS, DURACION, CARGA_PASSWORD, ESTUDIANTES, COORDINADORES,
//            CALIF_DESDE, CALIF_HASTA, SALIDA (archivo JSON del resumen).
import http from 'k6/http';
import { check, fail } from 'k6';
import exec from 'k6/execution';
import { Counter, Rate } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://localhost';
const CLAVE = __ENV.CARGA_PASSWORD;
const ESTUDIANTES = parseInt(__ENV.ESTUDIANTES || '300', 10);
const COORDINADORES = parseInt(__ENV.COORDINADORES || '5', 10);
const CALIF_DESDE = parseInt(__ENV.CALIF_DESDE || '0', 10);
const CALIF_HASTA = parseInt(__ENV.CALIF_HASTA || '0', 10);
const SLO_P95_MS = parseInt(__ENV.SLO_P95_MS || '300', 10);

export const options = {
  scenarios: {
    carga: {
      executor: 'constant-vus',
      vus: parseInt(__ENV.VUS || '20', 10),
      duration: __ENV.DURACION || '5m',
      gracefulStop: '15s',
    },
  },
  thresholds: {
    // SLO de la sección 7 del ADR: consultas simultáneas de perfil y tablero.
    'http_req_duration{grupo:consulta}': [`p(95)<${SLO_P95_MS}`],
    'http_req_duration{operacion:perfil}': [`p(95)<${SLO_P95_MS}`],
    'http_req_duration{operacion:tablero}': [`p(95)<${SLO_P95_MS}`],
    'http_req_duration{operacion:correccion}': ['p(95)<1000'],
    errores: ['rate==0'],
    fugas_de_datos: ['count==0'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

const operaciones = new Counter('operaciones');            // sin contar el ingreso
const errores = new Rate('errores');                       // respuesta inesperada o error de red
const fugasDeDatos = new Counter('fugas_de_datos');        // un usuario recibió datos ajenos
const correccionesOk = new Counter('correcciones_ok');     // PATCH con 200 (debe igualar el historial)
const correccionesSinCambio = new Counter('correcciones_sin_cambio'); // 400: la nota ya tenía ese valor

const pad = (n, ancho) => String(n).padStart(ancho, '0');

// Estado de cada VU (en k6 las variables de módulo son propias de cada VU).
let estudiante = null;
let coordinacion = null;

function ingresar(usuario) {
  const jar = new http.CookieJar();
  const params = { jar, tags: { operacion: 'login', grupo: 'login' } };
  const formulario = http.get(`${BASE}/cuentas/ingresar/`, params);
  const token = formulario.html().find('input[name=csrfmiddlewaretoken]').attr('value');
  const r = http.post(`${BASE}/cuentas/ingresar/`,
    { username: usuario, password: CLAVE, csrfmiddlewaretoken: token },
    Object.assign({ redirects: 0 }, params));
  if (r.status !== 302) fail(`No se pudo ingresar como ${usuario} (HTTP ${r.status})`);
  const csrf = jar.cookiesForURL(BASE).csrftoken;
  return { usuario, jar, csrf: csrf ? csrf[0] : '' };
}

function iniciarSesiones() {
  const vu = exec.vu.idInTest;
  const n = ((vu - 1) % ESTUDIANTES) + 1;
  estudiante = ingresar(`carga${pad(n, 4)}`);
  estudiante.codigo = `9${pad(n, 7)}`;
  coordinacion = ingresar(`carga_coord${pad(((vu - 1) % COORDINADORES) + 1, 2)}`);
}

function registrar(ok) {
  errores.add(!ok);
  operaciones.add(1);
}

function perfilPropio() {
  const r = http.get(`${BASE}/api/perfil/`, { jar: estudiante.jar, tags: { operacion: 'perfil', grupo: 'consulta' } });
  const codigo = r.status === 200 ? r.json('estudiante.codigo') : null;
  if (codigo !== null && codigo !== estudiante.codigo) fugasDeDatos.add(1);
  registrar(check(r, {
    'perfil: 200': (x) => x.status === 200,
    'perfil: solo el expediente propio': () => codigo === estudiante.codigo,
  }));
}

function perfilAjeno() {
  const otro = Math.floor(Math.random() * (ESTUDIANTES + 3)) + 1;
  const r = http.get(`${BASE}/api/perfil/?estudiante_id=${otro}`, {
    jar: estudiante.jar,
    tags: { operacion: 'perfil_ajeno', grupo: 'consulta' },
    responseCallback: http.expectedStatuses(200, 404),
  });
  // 404 es lo esperado; 200 solo es válido si el id elegido resultó ser el propio.
  const codigo = r.status === 200 ? r.json('estudiante.codigo') : null;
  if (codigo !== null && codigo !== estudiante.codigo) fugasDeDatos.add(1);
  registrar(check(r, {
    'expediente ajeno: 404 (o el propio)': (x) => x.status === 404 || codigo === estudiante.codigo,
  }));
}

const FILTROS = ['', '?facultad=1', '?facultad=2', '?programa=1', '?programa=2', '?programa=3',
  '?cohorte=2023-1', '?cohorte=2024-1', '?periodo=1', '?periodo=2', '?facultad=1&cohorte=2024-2'];

function tablero() {
  const filtro = FILTROS[Math.floor(Math.random() * FILTROS.length)];
  const r = http.get(`${BASE}/api/tablero/${filtro}`, {
    jar: coordinacion.jar, tags: { operacion: 'tablero', grupo: 'consulta', name: 'GET /api/tablero/' },
  });
  registrar(check(r, {
    'tablero: 200': (x) => x.status === 200,
    'tablero: totales coherentes': (x) => x.status === 200 && x.json('totales.estudiantes') <= ESTUDIANTES + 3,
  }));
}

function correccion() {
  const id = CALIF_DESDE + Math.floor(Math.random() * (CALIF_HASTA - CALIF_DESDE + 1));
  const nota = (Math.floor(Math.random() * 51) / 10).toFixed(1);
  const r = http.patch(`${BASE}/api/calificaciones/${id}/`,
    JSON.stringify({ nota, motivo: 'Prueba de carga' }), {
      jar: coordinacion.jar,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': coordinacion.csrf, Referer: `${BASE}/` },
      tags: { operacion: 'correccion', grupo: 'escritura', name: 'PATCH /api/calificaciones/{id}/' },
      responseCallback: http.expectedStatuses(200, 400),
    });
  if (r.status === 200) correccionesOk.add(1);
  if (r.status === 400) correccionesSinCambio.add(1);
  registrar(check(r, { 'corrección: 200 o 400 (ya tenía ese valor)': (x) => x.status === 200 || x.status === 400 }));
}

export default function () {
  if (estudiante === null) iniciarSesiones();
  const azar = Math.random();
  if (azar < 0.60) perfilPropio();
  else if (azar < 0.62) perfilAjeno();
  else if (azar < 0.90) tablero();
  else correccion();
}

export function handleSummary(datos) {
  const m = datos.metrics;
  const valor = (nombre, campo) => (m[nombre] ? m[nombre].values[campo] : undefined);
  const ms = (v) => (v === undefined ? '—' : `${v.toFixed(1)} ms`);
  const lineas = [
    '',
    `Operaciones: ${valor('operaciones', 'count')} (${(valor('operaciones', 'rate') || 0).toFixed(1)}/s)`,
    `p95 consultas: ${ms(valor('http_req_duration{grupo:consulta}', 'p(95)'))}`
      + `  (perfil ${ms(valor('http_req_duration{operacion:perfil}', 'p(95)'))},`
      + ` tablero ${ms(valor('http_req_duration{operacion:tablero}', 'p(95)'))})`,
    `p95 correcciones: ${ms(valor('http_req_duration{operacion:correccion}', 'p(95)'))}`,
    `Errores: ${((valor('errores', 'rate') || 0) * 100).toFixed(2)} %`,
    `Fugas de datos: ${valor('fugas_de_datos', 'count') || 0}`,
    `Correcciones exitosas: ${valor('correcciones_ok', 'count') || 0}`,
    `Umbrales: ${Object.entries(m).filter(([, x]) => x.thresholds)
      .map(([k, x]) => `${k} ${Object.values(x.thresholds).every((t) => t.ok) ? 'OK' : 'FALLA'}`).join(' · ')}`,
    '',
  ];
  const salida = { stdout: lineas.join('\n') };
  if (__ENV.SALIDA) salida[__ENV.SALIDA] = JSON.stringify(datos, null, 2);
  return salida;
}
