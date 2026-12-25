// Servidor: medidas en vivo con su evolución, encendidos y apagones, red, espacio y copias.
import { html, useEffect, useMemo, useState } from "../preact.js";
import { api, cargarMetricas, conParametro, ir, useEstado } from "../almacen.js";
import { Chip, Grafica, Vacio } from "../componentes/comun.js";
import { Icono } from "../iconos.js";
import { EspacioDocker } from "../componentes/resumenes.js";
import { bytes, duracion, fecha, porcentaje, velocidad } from "../formato.js";

function Medidor({ nombre, valor, texto, unidad, nota, serie, max = 100, aviso, critico, color }) {
  const tono = valor == null ? "" : valor >= critico ? "critico" : valor >= aviso ? "aviso" : "";
  return html`<div class=${`hoja medidor ${tono ? "medidor--" + tono : ""}`}>
    <span class="medidor__nombre">${nombre}</span>
    <span class="medidor__valor">${texto}${unidad && html`<small>${unidad}</small>`}</span>
    <${Grafica} valores=${serie} max=${max} color=${tono === "critico" ? "var(--babor)" : tono === "aviso" ? "var(--ambar-vivo)" : color} etiqueta=${`${nombre} en las últimas 24 horas`} />
    <span class="medidor__nota">${nota}</span>
  </div>`;
}

function resumenCortes(encendidos) {
  const mes = Date.now() / 1000 - 30 * 86400;
  const cortes = encendidos.filter((e) => e.corte && e.inicio > mes);
  if (!cortes.length) return "Sin apagones de golpe en 30 días";
  const total = cortes.reduce((s, e) => s + (e.apagado || 0), 0);
  return `${cortes.length} ${cortes.length === 1 ? "apagón" : "apagones"} de golpe en 30 días, ${duracion(total)} sin servicio`;
}

// Qué gasta cada contenedor ahora y cómo ha ido en el periodo elegido.
function Consumo({ horas }) {
  const { datos, metricas } = useEstado();
  const [orden, setOrden] = useState("memoria");
  const [series, setSeries] = useState({});
  useEffect(() => {
    let vivo = true;
    const cargar = () => api(`/api/consumo?horas=${horas}`).then((d) => vivo && setSeries(d.contenedores)).catch(() => {});
    cargar();
    const cada = setInterval(() => { if (!document.hidden) cargar(); }, 300_000);
    return () => { vivo = false; clearInterval(cada); };
  }, [horas]);
  const apps = useMemo(() => {
    const mapa = {};
    for (const app of datos.apps) for (const nombre of app.contenedores) mapa[nombre] = app;
    return mapa;
  }, [datos.apps]);
  const actuales = Object.entries(metricas?.contenedores || {}).sort(([a, x], [b, y]) => (y[orden] || 0) - (x[orden] || 0) || a.localeCompare(b));
  const total = metricas?.memoria?.total;
  const suma = actuales.reduce((s, [, c]) => s + c.memoria, 0);
  const tope = Math.max(1, ...Object.values(series).flatMap((s) => s[orden]).filter((v) => v != null));

  return html`<section class="seccion" style=${{ marginTop: "40px" }}>
    <div class="seccion__cabeza">
      <h2 class="seccion__titulo">Consumo de los contenedores</h2>
      <span class="seccion__nota">${actuales.length ? `${bytes(suma)} entre todos${total ? `, ${porcentaje((100 * suma) / total)} de la memoria` : ""}` : ""}</span>
      <div class="filtros" role="group" aria-label="Ordenar por">
        ${[["memoria", "Memoria"], ["cpu", "CPU"]].map(([valor, texto]) => html`<button type="button" key=${valor} class="filtro" aria-pressed=${orden === valor ? "true" : "false"} onClick=${() => setOrden(valor)}>${texto}</button>`)}
      </div>
    </div>
    <div class="hoja lista">
      ${!actuales.length && html`<${Vacio} titulo="Aún no hay medidas.">Se toman cada medio minuto de los contenedores en marcha.<//>`}
      ${actuales.map(([nombre, c]) => {
        const app = apps[nombre];
        const lleno = c.limite ? (100 * c.memoria) / c.limite : null;
        return html`<div class="fila fila-consumo" key=${nombre}>
          <div style=${{ minWidth: 0 }}>
            <div class="fila__nombre">${nombre}</div>
            ${app && html`<a class="fila__sub" href=${conParametro("app", app.id)} onClick=${(e) => { e.preventDefault(); ir(conParametro("app", app.id)); }}>${app.nombre}</a>`}
          </div>
          <div class="fila-consumo__grafica">${series[nombre]
            ? html`<${Grafica} valores=${series[nombre][orden]} max=${tope} alto=${32} color=${orden === "cpu" ? "var(--info)" : "var(--estribor)"}
                etiqueta=${`${orden === "cpu" ? "CPU" : "Memoria"} de ${nombre} en el periodo`} />` : null}</div>
          <div class="numeros fila-consumo__cifra"><strong>${bytes(c.memoria)}</strong>
            <div class=${`fila__sub ${lleno >= 90 ? "texto-aviso" : ""}`}>${lleno != null ? `${porcentaje(lleno)} de ${bytes(c.limite)}` : "sin límite"}</div></div>
          <div class="numeros fila-consumo__cifra"><strong>${c.cpu != null ? porcentaje(c.cpu, 1) : "—"}</strong><div class="fila__sub">CPU</div></div>
        </div>`;
      })}
    </div>
  </section>`;
}

export function Servidor() {
  const { datos, metricas, historial } = useEstado();
  const [horas, setHoras] = useState(24);
  const [verTodos, setVerTodos] = useState(false);
  useEffect(() => { cargarMetricas(horas).catch(() => {}); }, [horas]);
  const m = metricas || {};
  const h = historial || [];
  const disco = m.discos?.[0];
  const red = datos.red || {};
  const copias = datos.copias;
  const serie = (clave) => h.map((x) => x[clave]);
  const maxRed = Math.max(1, ...h.map((x) => Math.max(x.rx || 0, x.tx || 0)));
  const encendidos = [...(datos.encendidos || [])].reverse();

  return html`<div>
    <header class="cabecera">
      <div>
        <h1 class="cabecera__titulo">${datos.equipo || "Servidor"}</h1>
        <p class="cabecera__texto">${m.arranque ? `Encendido desde ${fecha(m.arranque)}, hace ${duracion(Date.now() / 1000 - m.arranque)}. ` : ""}${m.nucleos ? `${m.nucleos} núcleos, ${bytes(m.memoria?.total)} de memoria.` : ""}</p>
      </div>
      <div class="filtros" role="group" aria-label="Periodo de las gráficas">
        ${[[24, "24 horas"], [168, "7 días"]].map(([valor, texto]) => html`<button type="button" class="filtro" aria-pressed=${horas === valor ? "true" : "false"} onClick=${() => setHoras(valor)}>${texto}</button>`)}
      </div>
    </header>

    <div class="medidores">
      <${Medidor} nombre="CPU" valor=${m.cpu} texto=${m.cpu != null ? Math.round(m.cpu) : "—"} unidad="%" aviso=${80} critico=${95}
        serie=${serie("cpu")} color="var(--info)" nota=${m.carga ? `Carga ${m.carga.map((c) => c.toFixed(2)).join(" / ")}` : ""} />
      <${Medidor} nombre="Memoria" valor=${m.memoria?.uso} texto=${m.memoria?.uso != null ? Math.round(m.memoria.uso) : "—"} unidad="%" aviso=${85} critico=${92}
        serie=${serie("memoria")} color="var(--estribor)" nota=${m.memoria ? `${bytes(m.memoria.disponible)} libres de ${bytes(m.memoria.total)}` : ""} />
      <${Medidor} nombre=${`Disco ${disco?.punto || ""}`} valor=${disco?.uso} texto=${disco ? Math.round(disco.uso) : "—"} unidad="%" aviso=${85} critico=${95}
        serie=${serie("disco")} color="var(--tinta-2)" nota=${disco ? `${bytes(disco.libre)} libres de ${bytes(disco.total)}` : ""} />
      <${Medidor} nombre="Temperatura" valor=${m.temperatura} texto=${m.temperatura != null ? Math.round(m.temperatura) : "—"} unidad="°C" aviso=${80} critico=${90}
        serie=${serie("temperatura")} color="var(--senal)" nota="Máxima de la CPU en cada intervalo" />
    </div>

    <${Consumo} horas=${horas} />

    <div class="dos-columnas" style=${{ marginTop: "40px" }}>
      <section class="seccion">
        <div class="seccion__cabeza"><h2 class="seccion__titulo">Red</h2><span class="seccion__nota">${red.interfaz || ""}</span></div>
        <div class="hoja" style=${{ padding: "18px" }}>
          <dl class="datos">
            <dt>Enlace</dt><dd>${red.velocidad ? `${red.velocidad >= 1000 ? red.velocidad / 1000 + " Gb/s" : red.velocidad + " Mb/s"}` : "—"}${red.estado && red.estado !== "up" ? ` (${red.estado})` : ""}
              ${red.velocidad && red.velocidad < 1000 && !red.inalambrica ? html` <${Chip} tono="aviso">por debajo de 1 Gb/s<//>` : null}</dd>
            <dt>Cortes hoy</dt><dd>${red.caidas_hoy ? html`<span class="texto-aviso">${red.caidas_hoy}</span>` : "ninguno"}</dd>
            <dt>Ahora</dt><dd class="numeros">↓ ${velocidad(m.bajada)} ↑ ${velocidad(m.subida)}</dd>
          </dl>
          <div style=${{ marginTop: "14px" }}>
            <${Grafica} valores=${serie("rx")} max=${maxRed} color="var(--info)" alto=${44} etiqueta="Tráfico de bajada" />
            <${Grafica} valores=${serie("tx")} max=${maxRed} color="var(--estribor)" alto=${44} etiqueta="Tráfico de subida" />
            <div class="leyenda" style=${{ marginTop: "6px" }}><span><i style=${{ background: "var(--info)" }}></i>bajada</span><span><i style=${{ background: "var(--estribor)" }}></i>subida</span></div>
          </div>
        </div>
      </section>

      <section class="seccion">
        <div class="seccion__cabeza"><h2 class="seccion__titulo">Copias de seguridad</h2></div>
        <div class="hoja" style=${{ padding: "18px" }}>
          ${!copias && html`<p class="texto-2">No encuentro el estado de las copias (estado.json).</p>`}
          ${copias?.ultima && html`<dl class="datos">
            <dt>Última copia</dt><dd class=${copias.ultima.resultado === "ok" ? "" : "texto-critico"}>${fecha(copias.ultima.ts)}${copias.ultima.resultado === "ok" ? "" : " (falló)"}</dd>
            ${Object.entries(copias.ultima.detalles).map(([k, v]) => html`<dt key=${k}>${k}</dt><dd key=${k + "v"}>${v}</dd>`)}
            ${copias.prueba && html`<dt>Prueba de restauración</dt><dd>${fecha(copias.prueba.ts)}${copias.prueba.resultado === "ok" ? ", bien" : ", falló"}</dd>`}
          </dl>`}
        </div>
      </section>
    </div>

    <div class="dos-columnas" style=${{ marginTop: "40px" }}>
      <section class="seccion">
        <div class="seccion__cabeza"><h2 class="seccion__titulo">Encendidos y apagones</h2><span class="seccion__nota">${resumenCortes(encendidos)}</span></div>
        <div class="hoja" style=${{ padding: "6px 18px" }}>
          <div class="linea-tiempo">
            ${encendidos.slice(0, verTodos ? undefined : 6).map((e) => html`<div key=${e.id} class=${`arranque ${e.corte ? "arranque--corte" : e.apagado != null ? "arranque--limpio" : ""}`}>
              <span class="arranque__marca" aria-hidden="true"></span>
              <div>
                <div>${e.actual ? "Ahora, desde " : ""}${fecha(e.inicio)}</div>
                <div class="fila__sub" style=${{ whiteSpace: "normal" }}>
                  ${e.apagado == null ? "Primer arranque del diario" : e.corte ? html`<span class="texto-critico">Se apagó de golpe</span> y estuvo ${duracion(e.apagado)} sin encender` : `Reinicio ordenado, ${duracion(e.apagado)} apagado`}
                </div>
              </div>
              <span class="seccion__nota numeros" title="Tiempo encendido">${e.actual ? duracion(Date.now() / 1000 - e.inicio) : duracion(e.fin - e.inicio)}</span>
            </div>`)}
          </div>
          ${encendidos.length > 6 && html`<button type="button" class="menores__boton" style=${{ padding: "10px 0" }} aria-expanded=${verTodos ? "true" : "false"} onClick=${() => setVerTodos(!verTodos)}>
            <${Icono} nombre="derecha" />${verTodos ? "Ver menos" : `Ver los ${encendidos.length}`}</button>`}
        </div>
      </section>

      <section class="seccion">
        <div class="seccion__cabeza"><h2 class="seccion__titulo">Espacio de Docker</h2><span class="seccion__nota">${datos.docker_disco ? "Se recalcula cada 30 min" : ""}</span></div>
        <div class="hoja" style=${{ padding: "18px" }}><${EspacioDocker} datos=${datos.docker_disco} /></div>
      </section>
    </div>
  </div>`;
}
