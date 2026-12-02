/* Gráficos del perfil y del tablero (Chart.js). Los datos vienen de json_script. */
(function () {
  if (typeof Chart === 'undefined') return;

  const css = getComputedStyle(document.documentElement);
  const color = (v) => css.getPropertyValue(v).trim();
  const num = (v) => v.toLocaleString('es-CO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const leer = (id) => {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  };

  Chart.defaults.color = color('--tenue');
  Chart.defaults.borderColor = color('--borde');
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

  const ejeNota = { min: 0, max: 5, ticks: { stepSize: 1 } };

  function lineaUmbral(etiqueta, valor, n, colorLinea) {
    return {
      type: 'line', label: `${etiqueta} (${num(valor)})`, data: Array(n).fill(valor),
      borderColor: colorLinea, borderDash: [6, 4], borderWidth: 2, pointRadius: 0, fill: false,
    };
  }

  const perfil = leer('datos-perfil');
  if (perfil) {
    const areas = perfil.areas;
    const lienzo = document.getElementById('grafico-areas');
    if (lienzo && areas.length) {
      new Chart(lienzo, {
        type: 'bar',
        data: {
          labels: areas.map((a) => a.area),
          datasets: [
            {
              label: 'Promedio', data: areas.map((a) => a.promedio), borderRadius: 6, maxBarThickness: 70,
              backgroundColor: areas.map((a) => a.refuerzo ? color('--refuerzo') : a.fortaleza ? color('--fortaleza') : color('--primario')),
            },
            lineaUmbral('Umbral de refuerzo', perfil.umbral_refuerzo, areas.length, color('--refuerzo')),
            lineaUmbral('Fortaleza', perfil.umbral_fortaleza, areas.length, color('--fortaleza')),
          ],
        },
        options: {
          maintainAspectRatio: false, scales: { y: ejeNota },
          plugins: { tooltip: { callbacks: {
            label: (c) => c.datasetIndex === 0 ? `Promedio ${num(c.parsed.y)} (${areas[c.dataIndex].notas} notas)` : c.dataset.label,
          } } },
        },
      });
    }

    const lienzoP = document.getElementById('grafico-periodos');
    if (lienzoP && perfil.periodos.length) {
      new Chart(lienzoP, {
        type: 'line',
        data: {
          labels: perfil.periodos.map((p) => p.periodo),
          datasets: [{
            label: 'Promedio del periodo', data: perfil.periodos.map((p) => p.promedio),
            borderColor: color('--primario'), backgroundColor: color('--primario'), pointRadius: 5, tension: 0.2,
          }, lineaUmbral('Umbral de refuerzo', perfil.umbral_refuerzo, perfil.periodos.length, color('--refuerzo'))],
        },
        options: {
          maintainAspectRatio: false, scales: { y: ejeNota },
          plugins: { tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${num(c.parsed.y)}` } } },
        },
      });
    }
  }

  const tablero = leer('datos-tablero');
  const lienzoT = document.getElementById('grafico-tablero');
  if (tablero && lienzoT && tablero.areas.length) {
    const areas = tablero.areas;
    new Chart(lienzoT, {
      type: 'bar',
      data: {
        labels: areas.map((a) => a.area),
        datasets: [{ label: 'Promedio', data: areas.map((a) => a.promedio), backgroundColor: color('--primario'), borderRadius: 6, maxBarThickness: 70 }],
      },
      options: {
        maintainAspectRatio: false, scales: { y: ejeNota },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => {
            const a = areas[c.dataIndex];
            return `Promedio ${num(a.promedio)} · ${a.estudiantes} estudiantes · ${a.notas} calificaciones`;
          } } },
        },
      },
    });
  }
})();
