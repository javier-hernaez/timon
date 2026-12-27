// Servidor: la máquina, debajo de la línea de agua. Su evolución, lo que corre en ella y por dónde se entra.
import { html, useEffect, useMemo, useState } from "../preact.js";
import { api, useEstado } from "../almacen.js";
import { Enlace, rutaApp } from "../rutas.js";
import { LineaDeAgua } from "../componentes/agua.js";
import { Cabecera, IconoApp, Opciones, Partes, Senal, Situacion, Vacio } from "../componentes/comun.js";
import { FilaContenedor, FilaUnidad, textoSondeo } from "../componentes/filas.js";
import { DIA, Grafica } from "../componentes/graficas.js";
import { FIJO, bytes, duracion, fecha, hace, plural, porcentaje, velocidad } from "../formato.js";

const HORA = 3600;
const grados = (v) => (v == null ? "—" : `${Math.round(v)}${FIJO}°C`);
const tantoPorCiento = (v) => porcentaje(v);

// Vuelve a pedir algo cada cierto tiempo mientras la página se vea.
function usePeriodico(ruta, segundos) {
  const [datos, setDatos] = useState(null);
  useEffect(() => {
    if (!ruta) return undefined;
    let vivo = true;
    const cargar = () => api(ruta).then((d) => vivo && setDatos(d)).catch(() => {}); // si falla, se queda lo que había
    cargar();
    const cada = setInterval(() => { if (!document.hidden) cargar(); }, segundos * 1000);
    return () => { vivo = false; clearInterval(cada); };
  }, [ruta]);
  return datos;
}

// ------------------------------------------------------------------- resumen
function Medida({ nombre, valor, nota, alta, clase = "", ...grafica }) {
  return html`<section class=${`medida ${clase}`}>
    <h2>${nombre}</h2>
    <p class="medida__valor">${alta && html`<${Senal} nivel="aviso" />`}<span class="cifra">${valor}</span>${nota && html` <span class="nota">${nota}</span>`}</p>
    <${Grafica} etiqueta=${nombre} ...${grafica} />
  </section>`;
}

// Las mismas medidas en una tabla, con la media de cada hora (o de cada seis).
function Tabla({ historial, largo }) {
  const filas = useMemo(() => {
    const tramos = new Map();
    for (const h of historial) {
      const d = new Date(h.ts * 1000);
      d.setHours(largo ? Math.floor(d.getHours() / 6) * 6 : d.getHours(), 0, 0, 0);
      const ts = d / 1000;
      tramos.set(ts, [...(tramos.get(ts) || []), h]);
    }
    const media = (lista, clave) => {
      const v = lista.map((h) => h[clave]).filter((x) => x != null);
      return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null;
    };
    return [...tramos].reverse().map(([ts, lista]) => ({ ts, cpu: media(lista, "cpu"), memoria: media(lista, "memoria"), disco: media(lista, "disco"), temperatura: media(lista, "temperatura") }));
  }, [historial, largo]);
  const cuando = (ts) => new Date(ts * 1000).toLocaleString("es-ES", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  return html`<details class="plegable"><summary>Ver los datos en tabla</summary>
    <div class="ancho"><table class="tabla numeros"><thead><tr><th scope="col">${largo ? "Media de 6 horas desde" : "Media de la hora de"}</th><th scope="col">CPU</th><th scope="col">Memoria</th><th scope="col">Disco</th><th scope="col">Temperatura</th></tr></thead>
      <tbody>${filas.map((f) => html`<tr key=${f.ts}><th scope="row">${cuando(f.ts)}</th><td>${porcentaje(f.cpu)}</td><td>${porcentaje(f.memoria)}</td><td>${porcentaje(f.disco)}</td><td>${grados(f.temperatura)}</td></tr>`)}</tbody></table></div>
  </details>`;
}

function Evolucion() {
  const { metricas: m, historial: delDia } = useEstado();
  const [horas, setHoras] = useState(24);
  const largo = horas > 24;
  const semana = usePeriodico(largo ? `/api/metricas?horas=${horas}` : null, 1800);
  const historial = (largo ? semana?.historial : delDia) || [];
  const ahora = m?.ts || Date.now() / 1000;
  const medio = (largo ? semana?.paso || 1800 : 300) / 2;
  const serie = (clave, vivo) => ({
    desde: ahora - horas * HORA, hasta: ahora,
    puntos: [...historial.map((h) => ({ ts: Math.min(h.ts + medio, ahora), v: h[clave] })), ...(vivo == null ? [] : [{ ts: ahora, v: vivo }])],
  });
  const [disco, ...otros] = m?.discos || [];
  return html`<div class="evolucion">
    <${Opciones} etiqueta="Periodo de las gráficas" valor=${horas} alElegir=${setHoras} opciones=${[[24, "24 horas"], [168, "7 días"]]} />
    <div class="medidas">
      ${largo && html`<${Medida} nombre="CPU" clase="medida--ancha" valor=${porcentaje(m?.cpu)} nota="ahora" formato=${tantoPorCiento} ...${serie("cpu", m?.cpu)} />`}
      <${Medida} nombre="Memoria" valor=${porcentaje(m?.memoria?.uso)} nota=${m?.memoria && `${bytes(m.memoria.disponible)} libres`} alta=${m?.memoria?.uso >= 92} formato=${tantoPorCiento} ...${serie("memoria", m?.memoria?.uso)} />
      <${Medida} nombre="Disco" valor=${porcentaje(disco?.uso)} nota=${disco && `${bytes(disco.libre)} libres de ${bytes(disco.total)}`} alta=${disco?.uso >= 85} formato=${tantoPorCiento} ...${serie("disco", disco?.uso)} />
      <${Medida} nombre="Temperatura" valor=${grados(m?.temperatura)} nota="la más alta de la CPU" alta=${m?.temperatura >= 85} formato=${grados} ...${serie("temperatura", m?.temperatura)} />
    </div>
    ${otros.length > 0 && html`<p class="nota">${otros.map((d) => `${d.punto}: ${porcentaje(d.uso)} usado, ${bytes(d.libre)} libres`).join(". ")}.</p>`}
    ${historial.length > 0 && html`<${Tabla} historial=${historial} largo=${largo} />`}
  </div>`;
}

function Copias() {
  const { copias } = useEstado().datos;
  const { ultima, prueba } = copias || {};
  return html`<section id="copias"><h2>Copias de seguridad</h2>
    ${!ultima ? html`<p class="nota">No encuentro el estado de las copias. Timón lo lee de <code>estado.json</code>, en la carpeta que ponga <code>copias</code> en su configuración.</p>`
      : html`<dl class="datos"><dt>Última</dt><dd>${ultima.resultado === "ok" ? fecha(ultima.ts) : html`<${Situacion} nivel="critico">Falló ${fecha(ultima.ts)}<//>`}</dd>
        ${Object.entries(ultima.detalles).map(([k, v]) => html`<dt key=${k}>${k}</dt><dd>${v}</dd>`)}
        ${prueba && html`<dt>Prueba de restaurarla</dt><dd>${prueba.resultado === "ok" ? `bien, ${hace(prueba.ts)}` : html`<${Situacion} nivel="critico">Falló ${fecha(prueba.ts)}<//>`}</dd>`}</dl>`}
  </section>`;
}

function Encendidos() {
  const { datos } = useEstado();
  const [todos, setTodos] = useState(false);
  const ahora = Date.now() / 1000;
  const lista = [...(datos.encendidos || [])].reverse();
  const cortes = lista.filter((e) => e.corte && e.inicio > ahora - 30 * DIA);
  const como = (e) => {
    if (e.apagado == null) return "El primero del que hay registro";
    if (e.corte) return html`<${Situacion} nivel="aviso">Volvió tras un apagón de ${duracion(e.apagado)}<//>`;
    return `Reinicio ordenado, ${duracion(e.apagado)} apagado`;
  };
  return html`<section id="encendidos"><h2>Encendidos y apagones</h2>
    <p class="nota">${cortes.length ? `${plural(cortes.length, "apagón", "apagones")} de golpe en 30 días, ${duracion(cortes.reduce((s, e) => s + (e.apagado || 0), 0))} sin servicio.` : "Ningún apagón de golpe en 30 días."}</p>
    <ul class="lista">${lista.slice(0, todos ? undefined : 4).map((e) => html`<li key=${e.id} class="fila"><div class="fila__texto">
      <p>${e.actual ? `Ahora, desde ${fecha(e.inicio)}` : fecha(e.inicio).replace(/^./, (l) => l.toUpperCase())}</p><p class="nota">${como(e)}</p></div>
      <span class="nota">${e.actual ? "lleva " : ""}${duracion((e.actual ? ahora : e.fin) - e.inicio)}</span></li>`)}</ul>
    ${lista.length > 4 && html`<button type="button" class="ver-mas" aria-expanded=${todos ? "true" : "false"} onClick=${() => setTodos(!todos)}>${todos ? "Ver solo los últimos" : `Ver los ${lista.length}`}</button>`}
  </section>`;
}

function Espacio() {
  const d = useEstado().datos.docker_disco;
  const partes = d && [["Imágenes", d.imagenes, `${d.imagenes.total}, ${d.imagenes.sin_usar} sin usar`], ["Volúmenes", d.volumenes, `${d.volumenes.total}, ${d.volumenes.sin_usar} sin usar`],
    ["Caché de compilación", d.cache], ["Contenedores", d.contenedores, `${d.contenedores.total}`]].sort(([, a], [, b]) => b.bytes - a.bytes);
  const tope = partes ? Math.max(1, partes[0][1].bytes) : 1;
  return html`<section id="espacio"><h2>Espacio de Docker</h2>
    ${!partes ? html`<p class="nota">Calculándolo. Tarda un poco la primera vez.</p>` : html`
      <ul class="gastos">${partes.map(([nombre, p, cuantos]) => html`<li key=${nombre}>
        <span>${nombre}${cuantos && html` <span class="nota">${cuantos}</span>`}</span><span class="numeros">${bytes(p.bytes)}</span>
        <span class="espacio" role="img" aria-label=${`${bytes(p.bytes)}, de los que se pueden recuperar ${bytes(p.recuperable)}`}>
          ${p.bytes > p.recuperable && html`<i style=${{ width: `${(100 * (p.bytes - p.recuperable)) / tope}%` }}></i>`}${p.recuperable > 0 && html`<i class="espacio__libre" style=${{ width: `${(100 * p.recuperable) / tope}%` }}></i>`}</span></li>`)}</ul>
      <p class="nota">La parte clara se puede recuperar, ${bytes(partes.reduce((s, [, p]) => s + p.recuperable, 0))} en total. Sin tocar lo que está en marcha: <code>docker image prune -a</code> y <code>docker builder prune</code>.</p>`}
  </section>`;
}

const Resumen = () => html`<${Evolucion} /><div class="tres"><${Copias} /><${Encendidos} /><${Espacio} /></div>`;

// -------------------------------------------------------------- contenedores
const CONTENEDORES = [["app", "Por app"], ["memoria", "Por memoria"], ["cpu", "Por CPU"]];

function Contenedores() {
  const { datos, metricas: m } = useEstado();
  const [orden, setOrden] = useState("app");
  const consumo = usePeriodico("/api/consumo?horas=24", 300);
  const series = useMemo(() => Object.fromEntries(Object.entries(consumo?.contenedores || {}).map(([nombre, s]) => [nombre, s.memoria.map((v, i) => ({ ts: consumo.desde + (i + 0.5) * consumo.paso, v }))])), [consumo]);
  const { apps, contenedores } = datos;
  if (!contenedores.length) return html`<${Vacio} titulo="No hay contenedores.">O Docker no responde: mira en Ajustes de dónde salen los datos.<//>`;

  const ahora = m?.ts || Date.now() / 1000;
  const appDe = new Map(apps.flatMap((app) => app.contenedores.map((nombre) => [nombre, app])));
  const puesto = (c) => (appDe.has(c.nombre) ? apps.indexOf(appDe.get(c.nombre)) : apps.length);
  const gasto = (c) => m?.contenedores?.[c.nombre]?.[orden] ?? -1;
  const lista = [...contenedores].sort((a, b) => (orden === "app" ? puesto(a) - puesto(b) : gasto(b) - gasto(a)) || a.nombre.localeCompare(b.nombre));
  const esSuelto = (c) => orden === "app" && !c.proyecto && !appDe.has(c.nombre);
  const sueltos = lista.filter(esSuelto);
  const enMarcha = contenedores.filter((c) => c.estado === "running").length;
  const suma = Object.values(m?.contenedores || {}).reduce((s, c) => s + c.memoria, 0);
  const filas = (cs) => html`<ul class="lista">${cs.map((c) => html`<${FilaContenedor} key=${c.nombre} contenedor=${c} app=${appDe.get(c.nombre) || null} serie=${series[c.nombre]} periodo=${{ desde: ahora - DIA, hasta: ahora }} />`)}</ul>`;
  return html`<div>
    <div class="encima"><p>${enMarcha === contenedores.length ? `${plural(enMarcha, "contenedor", "contenedores")} en marcha` : `${enMarcha} de ${contenedores.length} contenedores en marcha`}${suma ? `, ${bytes(suma)} entre todos` : ""}. La línea es su memoria en 24 horas.</p>
      <${Opciones} etiqueta="Ordenar" valor=${orden} alElegir=${setOrden} opciones=${CONTENEDORES} /></div>
    ${filas(lista.filter((c) => !esSuelto(c)))}
    ${sueltos.length > 0 && html`<section><h2>Sueltos</h2><p class="nota">No son de ningún proyecto: restos de pruebas y órdenes a mano. Los parados se pueden eliminar desde su menú.</p>${filas(sueltos)}</section>`}
  </div>`;
}

// ----------------------------------------------------------------- servicios
function Servicios() {
  const { unidades } = useEstado().datos;
  const tareas = unidades.filter((u) => u.nombre.endsWith(".timer"));
  const conTarea = new Set(tareas.map((t) => t.nombre));
  // Lo que lanza una tarea ya sale en ella; aparte solo si ha fallado.
  const servicios = unidades.filter((u) => !u.nombre.endsWith(".timer") && (!conTarea.has(u.programada) || u.activo === "failed"));
  if (!unidades.length) return html`<${Vacio} titulo="No hay servicios que vigilar.">Timón mira los tuyos, en <code>~/.config/systemd/user</code>, y los del sistema que importan.<//>`;
  const lista = (us) => html`<ul class="lista">${us.map((u) => html`<${FilaUnidad} key=${(u.usuario ? "u" : "s") + u.nombre} unidad=${u} />`)}</ul>`;
  const [tuyos, sistema] = [servicios.filter((u) => u.usuario), servicios.filter((u) => !u.usuario)];
  return html`<div>
    ${tuyos.length > 0 && html`<section><h2>Tus servicios</h2>${lista(tuyos)}</section>`}
    ${tareas.length > 0 && html`<section><h2>Tareas programadas</h2>${lista(tareas)}</section>`}
    ${sistema.length > 0 && html`<section><h2>Del sistema</h2><p class="nota">Aquí solo se ven. Para tocarlos hace falta <code>sudo</code> en la terminal.</p>${lista(sistema)}</section>`}
  </div>`;
}

// ----------------------------------------------------------------------- red
// El tope de la escala: un número redondo en la unidad que toque (KB/s, MB/s…).
function redondear(maximo) {
  const unidad = 1024 ** Math.max(1, Math.floor(Math.log2(Math.max(maximo, 1)) / 10));
  return ([1, 2, 5, 10, 20, 50, 100, 200, 500].find((n) => n * unidad >= maximo) || 1024) * unidad;
}

function Trafico() {
  const { metricas: m, historial } = useEstado();
  const ahora = m?.ts || Date.now() / 1000;
  const serie = (clave, vivo) => [...(historial || []).map((h) => ({ ts: Math.min(h.ts + 150, ahora), v: h[clave] })), ...(vivo == null ? [] : [{ ts: ahora, v: vivo }])];
  const [baja, sube] = [serie("rx", m?.bajada), serie("tx", m?.subida)];
  const max = redondear(Math.max(1, ...[...baja, ...sube].map((p) => p.v || 0)));
  const comun = { desde: ahora - DIA, hasta: ahora, max, formato: velocidad };
  return html`<div class="medidas medidas--dos">
    <${Medida} nombre="Bajada" valor=${velocidad(m?.bajada)} nota="ahora" puntos=${baja} ...${comun} />
    <${Medida} nombre="Subida" valor=${velocidad(m?.subida)} nota="ahora" puntos=${sube} ...${comun} />
  </div>
  <p class="nota">Últimas 24 horas. Las dos llegan hasta ${velocidad(max)}, para poder compararlas.</p>`;
}

const AMBITO = { local: "solo este equipo", todas: "toda la red", tailscale: "Tailscale", docker: "red de Docker", red: "red de casa" };

function Puertos({ puertos }) {
  return html`<ul class="puertos">${puertos.map((p) => {
    const quien = p.app || p.contenedor || p.unidad || p.conocido || p.proceso || "Otro programa del sistema";
    const detras = [p.contenedor, p.unidad].filter((x) => x && x !== quien);
    if (p.ambito !== "local") detras.push(`${AMBITO[p.ambito] || p.ambito} (${p.ip})`);
    return html`<li key=${p.ip + p.puerto} class="fila"><strong class="numeros">${p.puerto}</strong><div class="fila__texto"><p>${quien}</p>${detras.length > 0 && html`<p class="nota">${detras.join(", ")}</p>`}</div></li>`;
  })}</ul>`;
}

function Red() {
  const { datos } = useEstado();
  const red = datos.red || {};
  const lenta = red.velocidad && red.velocidad < 1000 && !red.inalambrica;
  const enlace = red.velocidad ? (red.velocidad >= 1000 ? `${(red.velocidad / 1000).toLocaleString("es-ES")}${FIJO}Gb/s` : `${red.velocidad}${FIJO}Mb/s`) : "sin saber a qué velocidad";
  const publicos = Object.entries(datos.publicos || {});
  const ocupados = new Set(datos.puertos.map((p) => p.puerto));
  const libre = Array.from({ length: 10 }, (_, i) => 8000 + 10 * i).find((p) => !ocupados.has(p));
  const abiertos = datos.puertos.filter((p) => p.ambito !== "local" && p.ambito !== "docker");
  return html`<div>
    <section>
      <div class="encima"><p>${red.estado && red.estado !== "up" ? html`<${Situacion} nivel="critico">Sin enlace en ${red.interfaz}<//>`
        : lenta ? html`<${Situacion} nivel="aviso">${red.interfaz} va a ${enlace}, por debajo de 1 Gb/s<//>` : `${red.interfaz || "La red"}, ${red.inalambrica ? "por wifi" : `a ${enlace}`}.`}
        ${" "}${red.caidas_hoy ? html`<${Situacion} nivel="aviso">${plural(red.caidas_hoy, "corte")} hoy<//>` : "Sin cortes hoy."}</p></div>
      <${Trafico} />
    </section>
    ${publicos.length > 0 && html`<section><h2>Cómo se ve desde internet</h2>
      <p class="nota">Cada app se prueba por IPv4 y por IPv6 por separado: a veces el operador bloquea solo una.</p>
      <ul class="lista">${publicos.map(([id, sondeo]) => {
        const app = datos.apps.find((a) => a.id === id);
        return html`<li key=${id} class="fila fila--publico"><${IconoApp} app=${app} tam="s" />
          <div class="fila__texto"><p class="fila__nombre">${app ? html`<${Enlace} a=${rutaApp(id)} class="fila__enlace">${app.nombre}<//>` : id}</p><p class="nota nota--una">${sondeo.url.replace(/^https?:\/\//, "")}</p></div>
          ${["ipv4", "ipv6"].map((f) => { const s = textoSondeo(sondeo[f]); return html`<p key=${f} class="fila__sondeo"><span class="nota">${f === "ipv4" ? "IPv4" : "IPv6"}</span> <${Situacion} nivel=${s.nivel}>${s.texto}<//></p>`; })}</li>`;
      })}</ul></section>`}
    <section><h2>Puertos abiertos a la red</h2>
      ${abiertos.length ? html`<p class="nota">A estos se llega desde otros equipos.</p><${Puertos} puertos=${abiertos} />` : html`<p class="nota">Ninguno: no se llega a nada desde otro equipo.</p>`}</section>
    <section><h2>Puertos solo de este equipo</h2>
      ${libre && html`<p class="nota">El siguiente libre para una app nueva es el <strong>${libre}</strong>.</p>`}
      <${Puertos} puertos=${datos.puertos.filter((p) => !abiertos.includes(p))} /></section>
  </div>`;
}

const PARTES = { contenedores: ["Contenedores", Contenedores], servicios: ["Servicios", Servicios], red: ["Red", Red] };

export function Servidor({ parte }) {
  const { datos, metricas: m } = useEstado();
  const actual = PARTES[parte] ? parte : null;
  const Parte = actual ? PARTES[actual][1] : Resumen;
  const partes = [["Resumen", null], ...Object.entries(PARTES).map(([id, [texto]]) => [texto, id])];
  return html`<div class="pagina pagina--corta">
      <${Cabecera} titulo="Servidor">${[datos.equipo, m?.nucleos && `${m.nucleos} núcleos`, m?.memoria && `${bytes(m.memoria.total)} de memoria`].filter(Boolean).join(", ")}${m?.arranque ? `. Encendido desde ${fecha(m.arranque)}` : ""}.<//>
      <${Partes} etiqueta="Partes del servidor" partes=${partes.map(([texto, id]) => ({ a: id ? `/servidor/${id}` : "/servidor", texto, actual: id === actual }))} />
    </div>
    <${LineaDeAgua} escala=${!actual} />
    <div class="mar"><div class="mar__dentro"><${Parte} /></div></div>`;
}
