// Seguridad: la puerta por la que pasan las webs. A quién ha parado, con qué se corta un ataque, cómo han ido los simulacros, qué hay que
// actualizar y quién vigila.
import { html, useEffect, useMemo, useState } from "../preact.js";
import { anotarTocado, api, avisar, cargarEstado, useEstado, usePeriodico } from "../almacen.js";
import { conConfirmacion } from "../llaves.js";
import { Enlace, alSitio } from "../rutas.js";
import { accionUnidad } from "../componentes/acciones.js";
import { ListaEventos } from "../componentes/bitacora.js";
import { BotonAccion, BotonMenu, Cabecera, IconoApp, Situacion, Tiempo, Vacio, confirmar, useAccion } from "../componentes/comun.js";
import { BarrasHoras, DIA } from "../componentes/graficas.js";
import { duracion, fecha, hora, host, listaY, pais, plural } from "../formato.js";

const HORA = 3600;
const CABEN = 6;  // filas de una lista antes de «ver más»
const numero = (n) => n.toLocaleString("es-ES");
const mayuscula = (texto) => texto.replace(/^./, (l) => l.toUpperCase());

// ------------------------------------------------------------------ órdenes
// Las preguntas, por orden. Lo que se hace deprisa y sin perder nada (desbloquear, abrir) no pregunta.
const PREGUNTAS = {
  emergencia: () => ({ titulo: "¿Cerrarlo todo?", boton: "Cerrar todo", peligro: true,
    texto: "Se cierran todas las webs menos Timón, se echa a todo el mundo, se para lo que despliega solo y lo que usa a Claude, y se guardan pruebas. Tarda medio minuto. Después se vuelve a abrir desde aquí." }),
  cortar: (nombre, web) => ({ titulo: `¿Cerrar ${nombre}?`, boton: web ? "Cerrar la web" : "Cerrar las webs", peligro: true, texto: `${web ? "No contestará" : "No contestarán"} a nadie, tampoco a ti, hasta que ${web ? "la" : "las"} abras aquí.`,
    alerta: web && !web.tras_la_puerta ? "Todavía no pasa por la puerta, así que para cerrarla se paran sus programas." : null }),
  ataque: (nombre) => ({ titulo: `¿Modo ataque en ${nombre}?`, boton: "Activar", texto: "Durante una hora solo pasan tus equipos y quien ya tenga la sesión abierta. Los demás ven un aviso para que vuelvan más tarde." }),
  expulsar: (nombre, web) => ({ titulo: `¿Cerrar todas las sesiones${web ? ` de ${nombre}` : ""}?`, boton: "Cerrar sesiones", peligro: true,
    texto: web ? "Quien esté dentro tendrá que volver a entrar, tú también." : "Quien esté dentro de cualquier app tendrá que volver a entrar, tú también. En Timón solo queda abierta esta sesión." }),
  congelar: (nombre) => ({ titulo: `¿Congelar ${nombre}?`, boton: "Congelar", peligro: true, texto: "Sus programas se quedan quietos donde estén, sin apagarse: no hacen nada más, y lo que tuvieran en memoria se puede mirar. No responderá hasta que la descongeles." }),
  olvidar: (nombre) => ({ titulo: `¿Olvidar «${nombre}»?`, boton: "Olvidar", peligro: true, texto: "Se cierra su sesión de Timón y deja de pasar siempre por la puerta. Las que tenga en otras apps siguen abiertas: para echarlo también de ahí, cierra todas las sesiones." }),
};
// Lo que hay que confirmar con la contraseña o la llave, dicho en el diálogo que la pide.
const MOTIVOS = {
  perdonar: (nombre) => `Vas a dejar pasar otra vez a ${nombre}.`, calma: (nombre) => `Vas a quitar el modo ataque en ${nombre}.`, abrir: (nombre) => `Vas a abrir ${nombre}.`,
  descongelar: (nombre) => `Vas a poner en marcha ${nombre}.`, olvidar: (nombre) => `Vas a olvidar «${nombre}».`, fin: () => "Vas a terminar la emergencia y a abrirlo todo.",
};
const HECHO = {
  vetar: (nombre) => `${nombre} ya no puede entrar en ninguna web.`, perdonar: (nombre) => `${nombre} puede volver a entrar.`,
  ataque: (nombre) => `Modo ataque en ${nombre} durante una hora.`, calma: (nombre) => `Quitado el modo ataque en ${nombre}.`, cortar: (nombre) => `Cerrado: ${nombre}.`, abrir: (nombre) => `Abierto: ${nombre}.`,
  expulsar: () => "Sesiones cerradas.", congelar: (nombre) => `${nombre} está congelada.`, descongelar: (nombre) => `${nombre} está en marcha.`, olvidar: (nombre) => `«${nombre}» olvidado.`,
  pruebas: () => "Pruebas guardadas en el servidor.", emergencia: () => "Todo cerrado.", fin: () => "Todo abierto otra vez.",
};

// Lo que se sabe de la puerta y cómo mandarle algo. `web` va entera solo si la orden es para una.
function usePuerta() {
  const [vez, setVez] = useState(0);
  const datos = usePeriodico("/api/seguridad", 10, vez);
  const [ocupado, lanzar] = useAccion();
  const mandar = async (orden, cuerpo = {}, nombre = "", web = null) => {
    const pregunta = PREGUNTAS[orden]?.(nombre, web);
    if (pregunta && !await confirmar(pregunta)) return;
    await lanzar(`${orden} ${Object.values(cuerpo)[0] || ""}`, async () => {
      if (orden === "emergencia") anotarTocado("puerta:emergencia");
      try {
        const { falta } = await conConfirmacion(() => api(`/api/seguridad/${orden}`, { metodo: "POST", cuerpo }), MOTIVOS[orden]?.(nombre));
        if (!falta) avisar(HECHO[orden](nombre));
        else avisar(orden === "emergencia" ? "Cerrado, pero no se ha podido hacer todo. Mira aquí qué falta." : falta, { tono: "critico", duracion: 15000 });
      } finally {
        setVez((v) => v + 1);
        cargarEstado();
      }
    });
  };
  return { datos, mandar, releer: () => setVez((v) => v + 1), ocupada: (orden, sobre = "") => ocupado === `${orden} ${sobre}` };
}

// ------------------------------------------------------------------- resumen
function Frase({ d, nombreDe }) {
  const atacadas = d.webs.filter((w) => w.ataque);
  const { paradas, total } = d.webs.reduce((s, { dia: x }) => ({ paradas: s.paradas + x.paradas, total: s.total + x.paradas + x.pasan + x.conocidos }), { paradas: 0, total: 0 });
  const como = d.emergencia ? html`<${Situacion} nivel="critico">Todo está cerrado desde ${fecha(d.emergencia.desde)}.<//>`
    : d.todas.cortadas ? html`<${Situacion} nivel="aviso">Todas las webs están cerradas: no contestan a nadie.<//>`
    : d.todas.ataque || atacadas.length ? html`<${Situacion} nivel="aviso">Modo ataque en ${d.todas.ataque ? "todas las webs" : listaY(atacadas.map(nombreDe))}: solo pasan tus equipos y quien ya tenía la sesión abierta.<//>`
    : "Sin ataques ahora mismo.";
  return html`<p>${como}</p>
    <p>En 24 horas se han parado ${numero(paradas)} de ${numero(total)} peticiones, y hay ${plural(d.vetos_total, "dirección bloqueada", "direcciones bloqueadas")}.</p>
    ${d.error && html`<p><${Situacion} nivel="aviso">Ahora no se puede leer la puerta: ${d.error}. Esto es lo último que se supo.<//></p>`}`;
}

// Lo mismo, y en el mismo orden, que dice la terminal al dar la orden allí.
function Pasos({ emergencia, mandar, ocupada }) {
  return html`<section class="pasos-emergencia" aria-labelledby="ahora"><h2 id="ahora">Qué hacer ahora</h2>
    ${emergencia.fallos.length > 0 && html`<div class="cuidado"><p>Esto no se ha podido cerrar o guardar:</p><ul>${emergencia.fallos.map((f) => html`<li key=${f}>${f}</li>`)}</ul></div>`}
    <ol>
      <li>Desde otro equipo, cambia las contraseñas de Cloudflare, de GitHub y del correo, y cierra allí las demás sesiones.</li>
      <li>Mira en <${Enlace} a="/seguridad#sucesos">lo último<//> por dónde han entrado.${emergencia.pruebas ? html` Las pruebas están en <code>${emergencia.pruebas}</code>.` : ""}</li>
      <li>Cambia la contraseña de Centinela, en la terminal y desde su carpeta: <code>python3 -m centinela clave</code>. Después, el secreto con el que Timón abre cada app: <code>python3 -m timon pase</code>, con <code>--nuevo</code>.</li>
      <li>Olvida en <${Enlace} a="/seguridad#equipos">tus equipos<//> los que no reconozcas.</li>
      <li>Si una app estaba tocada, no la arregles: bórrala y móntala otra vez con una copia de antes del ataque.</li>
      <li>Cuando todo esté limpio, ábrelo.</li>
    </ol>
    <${BotonAccion} clase="boton--principal" ocupado=${ocupada("fin")} onClick=${() => mandar("fin")}>Abrir todo<//>
  </section>`;
}

// ---------------------------------------------------------------- prevención
function Prevencion({ d, nombreDe }) {
  const horas = useMemo(() => {
    const ultima = Math.floor(d.momento / HORA) * HORA;
    const porHora = new Map();
    for (const h of d.horas) porHora.set(h.hora, [...(porHora.get(h.hora) || []), h]);
    return Array.from({ length: 48 }, (_, i) => {
      const ts = ultima - (47 - i) * HORA;
      const lista = porHora.get(ts) || [];
      const suma = (que) => lista.reduce((s, h) => s + h[que], 0);
      const v = suma("paradas");
      const primera = [...lista].sort((a, b) => b.paradas - a.paradas)[0];
      const web = v > 1 && primera.paradas > 0.6 * v ? d.webs.find((w) => w.id === primera.web) : null;
      return { ts, v, nota: web && `${primera.paradas === v ? "" : "casi todas "}en ${nombreDe(web)}`, pasan: suma("pasan") + suma("conocidos"), fallos: suma("fallos") };
    });
  }, [d.horas]);
  const total = horas.reduce((s, h) => s + h.v, 0);
  const pico = horas.reduce((a, b) => (b.v > a.v ? b : a));
  const cuando = (ts) => mayuscula(new Date(ts * 1000).toLocaleString("es-ES", { weekday: "long", hour: "2-digit", minute: "2-digit" }));
  return html`<section id="prevencion"><h2>Prevención</h2>
    <p>Cada petición pasa por la puerta antes de llegar a tus webs. A quien ataca a una se le bloquea en todas, y cada vez durante más tiempo.</p>
    <h3>Peticiones paradas cada hora</h3>
    <${BarrasHoras} horas=${horas} resumen=${`Peticiones paradas cada hora en dos días: ${numero(total)} en total${total ? `; la hora con más, ${fecha(pico.ts)}, con ${numero(pico.v)}` : ""}.`} />
    <details class="plegable"><summary>Ver los datos en tabla</summary>
      <div class="ancho"><table class="tabla numeros"><thead><tr><th scope="col">Hora</th><th scope="col">Paradas</th><th scope="col">Han pasado</th><th scope="col">Contraseñas mal</th></tr></thead>
        <tbody>${[...horas].reverse().map((h) => html`<tr key=${h.ts}><th scope="row">${cuando(h.ts)}</th><td>${numero(h.v)}</td><td>${numero(h.pasan)}</td><td>${numero(h.fallos)}</td></tr>`)}</tbody></table></div>
    </details>
  </section>`;
}

// ---------------------------------------------------------------- extinción
function Extincion({ d: { todas, emergencia }, mandar, ocupada }) {
  const web = { web: "todas" };
  const fila = (titulo, nota, orden, boton) => html`<li key=${titulo} class="fila"><div class="fila__texto"><p class="fila__nombre">${titulo}</p><p class="nota">${nota}</p></div>
    <div class="fila__acciones"><${BotonAccion} ocupado=${ocupada(orden, orden === "pruebas" ? "" : "todas")} onClick=${() => mandar(orden, orden === "pruebas" ? {} : web, "todas las webs")}>${boton}<//></div></li>`;
  return html`<section id="extincion"><h2>Extinción</h2>
    <p>Para un ataque que ya está en marcha. La puerta pone sola el modo ataque, echa a quien parece haber acertado una contraseña y congela la app que hace algo raro. Esto es para hacerlo tú.</p>
    <ul class="lista">
      ${fila("Modo ataque en todas", todas.ataque ? `Puesto hasta ${fecha(todas.ataque.hasta)}.` : "Una hora en la que solo pasan tus equipos y quien ya tenga la sesión abierta.", todas.ataque ? "calma" : "ataque", todas.ataque ? "Quitar" : "Activar")}
      ${fila("Echar a todo el mundo", "Cierra las sesiones de todas las apps. En Timón queda solo esta.", "expulsar", "Cerrar sesiones")}
      ${fila("Cerrar todas las webs", todas.cortadas ? "Cerradas: no contestan a nadie." : "No contestan a nadie hasta que las abras. Timón sigue abierto.", todas.cortadas ? "abrir" : "cortar", todas.cortadas ? "Abrir" : "Cerrar")}
      ${fila("Guardar pruebas", "Qué está en marcha, las conexiones y los registros de 24 horas, para mirarlo con calma.", "pruebas", "Guardar")}
    </ul>
    ${!emergencia && html`<p class="nota">El botón de emergencia, arriba, lo hace todo a la vez.</p>`}
  </section>`;
}

// ---------------------------------------------------------------- simulacros
const SIMULACROS = [
  { cual: "ataque", unidad: "rompeolas-simulacro.service", titulo: "Un ataque",
    que: "Busca claves, prueba contraseñas, manda una avalancha, mete un minero y obliga a cerrarlo todo. Lo recibe una web puesta aparte para eso.",
    pregunta: "Se ataca a una web de mentira, puesta aparte. Las tuyas siguen funcionando igual." },
  { cual: "copia", unidad: "copias-prueba.service", titulo: "Restaurar la copia",
    que: "Como si este servidor hubiera desaparecido: se baja la copia entera y se arrancan con ella todas las apps, aparte de las de verdad.",
    pregunta: "Se baja la última copia y se arrancan con ella todas las apps, aparte de las de verdad. El servidor irá más cargado hasta que acabe." },
];
const ARRANCANDO = 90000;  // lo que puede tardar en dar señales después de lanzarlo, en milisegundos

const Ejercicios = ({ lista }) => html`<ul class="ejercicios">${lista.map((e) => html`<li key=${e.nombre}>
  <p>${e.bien ? e.nombre : html`<${Situacion} nivel="critico">${e.nombre}<//>`}</p><span class="nota numeros">${duracion(e.segundos)}</span>
  <p class="nota">${mayuscula(e.texto)}.</p></li>`)}</ul>`;

function Simulacro({ cual, unidad, titulo, que, pregunta, hecho, unidades, releer }) {
  const [lanzado, setLanzado] = useState(null);
  const [ocupado, lanzar] = useAccion();
  const ficha = unidades.find((u) => u.nombre === unidad);
  const siguiente = unidades.find((u) => u.nombre === ficha?.programada)?.siguiente;
  const { ejercicios = [], en_marcha: marcha, momento, dura } = hecho || {};
  const mal = ejercicios.filter((e) => !e.bien);
  // Hasta que cambie lo que había. No se comparan las horas: la de este aparato puede no ser la del servidor.
  const empieza = !marcha && lanzado?.habia === momento && performance.now() - lanzado.cuando < ARRANCANDO;
  const repetir = async () => {
    if (!await confirmar({ titulo: `¿Hacer ahora el simulacro${cual === "ataque" ? " de ataque" : " de restauración"}?`, texto: pregunta, boton: "Empezar" })) return;
    await lanzar("empezar", async () => {
      await api(`/api/unidades/${unidad}/arrancar`, { metodo: "POST" });
      setLanzado({ habia: momento, cuando: performance.now() });
      releer();
    });
  };
  const como = marcha ? html`<p role="status">En marcha: ${marcha.hechos} de ${marcha.total}.${marcha.ahora ? ` Ahora, «${marcha.ahora}».` : ""}</p>`
    : empieza ? html`<p role="status">Empezando…</p>`
    : !momento ? html`<p>Todavía no se ha hecho ninguno.</p>`
    : html`<p>${mal.length ? html`<${Situacion} nivel="critico">${ejercicios.length - mal.length} de ${ejercicios.length} bien<//>` : `${ejercicios.length} de ${ejercicios.length} bien`}, <${Tiempo} ts=${momento} />${dura ? `, en ${duracion(dura)}` : ""}.</p>`;
  return html`<div class="simulacro">
    <div class="fila"><div class="fila__texto"><h3>${titulo}</h3>${como}</div>
      ${ficha && html`<div class="fila__acciones"><${BotonAccion} ocupado=${Boolean(ocupado || marcha || empieza)} onClick=${repetir}>${marcha || empieza ? "En marcha" : momento ? "Repetir" : "Empezar"}<//></div>`}</div>
    <p class="nota">${que}${siguiente ? ` El próximo, ${fecha(siguiente)}.` : ""}</p>
    ${!marcha && mal.length > 0 && html`<${Ejercicios} lista=${mal} />`}
    ${ejercicios.length > 0 && html`<details class="plegable"><summary>${marcha && cual === "copia" ? "Ver el de la última vez" : `Ver ${plural(ejercicios.length, "ejercicio", "ejercicios")}`}</summary><${Ejercicios} lista=${ejercicios} /></details>`}
  </div>`;
}

function Simulacros({ d: { simulacros }, unidades, releer }) {
  const hay = SIMULACROS.filter((s) => simulacros[s.cual] || unidades.some((u) => u.nombre === s.unidad));
  if (!hay.length) return null;
  return html`<section id="simulacros"><h2>Simulacros</h2>
    <p>Lo que protege tus webs solo se sabe si funciona cuando se prueba. Se hacen solos cada cierto tiempo.</p>
    <div class="simulacros">${hay.map((s) => html`<${Simulacro} key=${s.cual} ...${s} hecho=${simulacros[s.cual]} unidades=${unidades} releer=${releer} />`)}</div>
  </section>`;
}

// ---------------------------------------------------------- fallos conocidos
const REVISION = "rompeolas-revision.service";

// El arreglo puede estar en varias versiones, «1.24.13, 1.25.7»: interesa el de la rama que se tiene.
function arregladoEn({ tiene, arreglo }) {
  const rama = (version) => version.replace(/^v/, "").split(".", 2).join(".");
  const versiones = arreglo.split(/,\s*/);
  return versiones.find((v) => rama(v) === rama(tiene)) || versiones[0];
}

// Una imagen con fallos: de quién es, cuántos lleva y el peor de ellos.
function FilaFallos({ imagen: { contenedores, criticos, altos, desde, peores: [peor] }, apps }) {
  const nombres = [...new Set(contenedores.map((c) => apps.find((a) => a.contenedores.includes(c))?.nombre || c))];
  const cuantos = listaY([criticos > 0 && plural(criticos, "crítico"), altos > 0 && plural(altos, "serio")]);
  return html`<li class="fila"><div class="fila__texto"><p class="fila__nombre">${listaY(nombres)}</p>
    <p>${criticos ? html`<${Situacion} nivel="aviso">${cuantos}<//>` : cuantos}, <span class="nota">desde ${fecha(desde).replace(/ a las .*/, "")}</span></p>
    <p class="nota">${contenedores.length > 1 || nombres[0] !== contenedores[0] ? `En ${listaY(contenedores)}. ` : ""}${criticos + altos > 1 ? "Por ejemplo, " : ""}<span translate="no">${peor.paquete} ${peor.tiene}</span>: arreglado en la ${arregladoEn(peor)} (${peor.id}).</p></div></li>`;
}

function Fallos({ revision, datos: { unidades, apps }, releer }) {
  const [todas, setTodas] = useState(false);
  const [ocupado, lanzar] = useAccion();
  const ficha = unidades.find((u) => u.nombre === REVISION);
  if (!revision && !ficha) return null;
  const siguiente = unidades.find((u) => u.nombre === ficha?.programada)?.siguiente;
  const { imagenes = [], sin_mirar: sinMirar = [], momento } = revision || {};
  const cuantos = (lista) => lista.reduce((s, i) => s + i.contenedores.length, 0);
  const con = imagenes.filter((i) => i.peores.length);
  const mirando = ficha?.activo === "activating";
  const mirar = () => lanzar("mirar", async () => {
    await api(`/api/unidades/${REVISION}/arrancar`, { metodo: "POST" });
    avisar("Mirando los contenedores. Tarda unos minutos.");
    releer();
  });
  return html`<section id="fallos"><h2>Fallos conocidos</h2>
    <p>Casi todos los ataques prueban fallos ya publicados contra programas que nadie ha puesto al día. Cada semana se mira cuáles llevan dentro los contenedores en marcha.</p>
    <div class="fila"><div class="fila__texto">
      <p>${mirando ? html`<span role="status">Mirando ahora.</span>` : !momento ? "Todavía no se ha mirado." : html`${con.length ? `Hay arreglo y falta ponerlo en ${cuantos(con)} de ${plural(cuantos(imagenes), "contenedor", "contenedores")}` : `Nada que arreglar en ${plural(cuantos(imagenes), "contenedor", "contenedores")}`}, mirados <${Tiempo} ts=${momento} />.`}</p>
      ${sinMirar.map((que) => html`<p key=${que}><${Situacion} nivel="aviso">${mayuscula(que)}.<//></p>`)}
      ${siguiente && html`<p class="nota">La próxima vez, ${fecha(siguiente)}.</p>`}</div>
      ${ficha && html`<div class="fila__acciones"><${BotonAccion} ocupado=${Boolean(ocupado || mirando)} onClick=${mirar}>${mirando ? "En marcha" : "Mirar ahora"}<//></div>`}</div>
    ${con.length > 0 && html`<ul class="lista">${con.slice(0, todas ? undefined : CABEN).map((i) => html`<${FilaFallos} key=${i.contenedores[0]} imagen=${i} apps=${apps} />`)}</ul>`}
    ${con.length > CABEN && html`<button type="button" class="ver-mas" aria-expanded=${todas ? "true" : "false"} onClick=${() => setTodas(!todas)}>${todas ? "Ver solo las peores" : `Ver las ${con.length}`}</button>`}
  </section>`;
}

// -------------------------------------------------------------- cada una
function FilaWeb({ web, app, nombre, todas, mandar, ocupada }) {
  const cerrada = web.cortada || (todas.cortadas && !web.mando);
  const cual = { web: web.id };
  const { pasan, conocidos, paradas } = web.dia;
  const estados = [cerrada && "Cerrada", web.congelada && "Congelada", web.ataque && `Modo ataque hasta las ${hora(web.ataque.hasta)}`].filter(Boolean);
  const total = pasan + conocidos + paradas;
  const cuenta = web.tras_la_puerta && (paradas ? `${numero(paradas)} ${paradas === 1 ? "parada" : "paradas"} de ${numero(total)} peticiones` : total ? `${numero(total)} ${total === 1 ? "petición" : "peticiones"}, ninguna parada` : "Sin peticiones");
  const boton = (orden, texto) => html`<${BotonAccion} ocupado=${ocupada(orden, web.id)} onClick=${() => mandar(orden, cual, nombre, web)}>${texto}<//>`;
  // A la vista, solo deshacer lo que esté puesto; lo demás, en su menú.
  const deshacer = web.mando ? null : web.congelada ? boton("descongelar", "Descongelar") : web.cortada && !todas.cortadas ? boton("abrir", "Abrir") : web.ataque ? boton("calma", "Quitar") : null;
  const ocupadaCon = ["cortar", "ataque", "expulsar", "congelar"].some((orden) => ocupada(orden, web.id));
  const opciones = () => [
    web.tras_la_puerta && !web.ataque && { texto: "Modo ataque una hora", icono: "escudo", hacer: () => mandar("ataque", cual, nombre, web) },
    web.expulsa && { texto: "Cerrar todas las sesiones", icono: "salir", hacer: () => mandar("expulsar", cual, nombre, web) },
    null,
    !web.cortada && { texto: "Cerrar", icono: "candado", peligro: true, hacer: () => mandar("cortar", cual, nombre, web) },
    !web.congelada && { texto: "Congelar", icono: "parar", peligro: true, hacer: () => mandar("congelar", cual, nombre, web) },
  ];
  return html`<li class="fila fila--web">
    <${IconoApp} app=${app} tam="s" otro="globo" />
    <div class="fila__texto"><p class="fila__nombre">${nombre}</p>
      ${estados.length > 0 && html`<p><${Situacion} nivel="aviso">${estados.join(". ")}<//></p>`}
      ${(cuenta || web.politica === "conocidos") && html`<p class="nota">${[cuenta, web.politica === "conocidos" && "solo para tus equipos"].filter(Boolean).join(", ")}</p>`}</div>
    <div class="fila__acciones">${deshacer}${web.mando ? html`<span class="hueco-menu"></span>`
      : ocupadaCon ? html`<${BotonAccion} clase="boton--icono boton--plano" ocupado aria-label="En ello" />` : html`<${BotonMenu} etiqueta=${`Opciones de ${nombre}`} opciones=${opciones} />`}</div>
  </li>`;
}

function Webs({ d, appDe, nombreDe, ...ordenes }) {
  const lista = (webs) => html`<ul class="lista">${webs.map((w) => html`<${FilaWeb} key=${w.id} web=${w} app=${appDe(w)} nombre=${nombreDe(w)} todas=${d.todas} ...${ordenes} />`)}</ul>`;
  const [dentro, fuera] = [d.webs.filter((w) => w.tras_la_puerta), d.webs.filter((w) => !w.tras_la_puerta)];
  return html`${dentro.length > 0 && html`<section id="webs"><h2>Tus webs</h2><p class="nota">En las últimas 24 horas.</p>${lista(dentro)}</section>`}
    ${fuera.length > 0 && html`<section><h2>Sin pasar por la puerta</h2><p class="nota">A estas no las protege todavía. Aun así se pueden cerrar, y se puede echar a quien esté dentro.</p>${lista(fuera)}</section>`}`;
}

const PLAZOS = [[1, "Un día"], [7, "Una semana"], [30, "Un mes"], [3650, "Para siempre"]];

function Bloquear({ mandar, ocupada }) {
  const [direccion, setDireccion] = useState("");
  const [dias, setDias] = useState(30);
  const enviar = (e) => { e.preventDefault(); mandar("vetar", { direccion: direccion.trim(), dias }, direccion.trim()).then(() => setDireccion("")); };
  return html`<details class="plegable"><summary>Bloquear una dirección a mano</summary>
    <form class="bloquear" onSubmit=${enviar}>
      <input class="campo mono" type="text" required maxlength="48" autocomplete="off" autocapitalize="none" spellcheck=${false} placeholder="203.0.113.7" aria-label="Dirección IP" value=${direccion} onInput=${(e) => setDireccion(e.target.value)} />
      <select class="campo" aria-label="Durante cuánto tiempo" value=${dias} onChange=${(e) => setDias(Number(e.target.value))}>${PLAZOS.map(([n, texto]) => html`<option key=${n} value=${n}>${texto}</option>`)}</select>
      <${BotonAccion} tipo="submit" ocupado=${ocupada("vetar", direccion.trim())}>Bloquear<//>
    </form></details>`;
}

function Vetadas({ d, nombreDe, mandar, ocupada }) {
  const [todas, setTodas] = useState(false);
  const porque = (v) => {
    const web = d.webs.find((w) => w.id === v.web);
    const queda = v.hasta - d.momento;
    return `${v.a_mano ? "La bloqueaste tú" : mayuscula(v.motivo)}${web ? `, en ${nombreDe(web)}` : ""}. ${queda > 1500 * DIA ? "Para siempre" : `Hasta ${fecha(v.hasta).replace(/ a las .*/, queda > 2 * DIA ? "" : "$&")}`}${v.golpes > 1 ? `; desde entonces ha llamado ${numero(v.golpes)} veces` : ""}.`;
  };
  const visibles = d.vetos.slice(0, todas ? undefined : CABEN);
  return html`<section id="vetadas"><h2>Direcciones bloqueadas</h2>
    ${!d.vetos.length ? html`<p class="nota">Ninguna ahora mismo.</p>` : html`<ul class="lista">${visibles.map((v) => html`<li key=${v.red} class="fila"><div class="fila__texto">
        <p class="fila__nombre numeros">${v.direccion}${pais(v.pais) && html` <span class="nota">${pais(v.pais)}</span>`}</p><p class="nota">${porque(v)}</p></div>
      <div class="fila__acciones"><${BotonAccion} ocupado=${ocupada("perdonar", v.direccion)} onClick=${() => mandar("perdonar", { direccion: v.direccion }, v.direccion)}>Desbloquear<//></div></li>`)}</ul>`}
    ${d.vetos.length > CABEN && html`<button type="button" class="ver-mas" aria-expanded=${todas ? "true" : "false"} onClick=${() => setTodas(!todas)}>${todas ? "Ver solo las últimas" : `Ver ${d.vetos.length < d.vetos_total ? `${d.vetos.length} de ${numero(d.vetos_total)}` : `las ${d.vetos.length}`}`}</button>`}
    <${Bloquear} mandar=${mandar} ocupada=${ocupada} />
  </section>`;
}

// ------------------------------------------------------- quién entra y quién mira
const NIVEL = { grave: "critico", aviso: "aviso", apunte: "info" };

function Sucesos({ d: { sucesos } }) {
  const [todos, setTodos] = useState(false);
  const eventos = sucesos.slice(0, todos ? undefined : CABEN).map((s) => ({ id: s.id, ts: s.momento, nivel: NIVEL[s.gravedad], texto: s.texto }));
  return html`<section id="sucesos"><h2>Lo último</h2>
    ${eventos.length ? html`<${ListaEventos} eventos=${eventos} />` : html`<p class="nota">Nada todavía.</p>`}
    ${sucesos.length > CABEN && html`<button type="button" class="ver-mas" aria-expanded=${todos ? "true" : "false"} onClick=${() => setTodos(!todos)}>${todos ? "Ver solo lo último" : `Ver ${sucesos.length} más atrás`}</button>`}
  </section>`;
}

function Equipos({ d: { equipos, este }, mandar, ocupada }) {
  return html`<section id="equipos"><h2>Tus equipos</h2>
    <p class="nota">Pasan siempre, también en modo ataque. Cada navegador se apunta solo cuando entras en Timón con él.</p>
    ${equipos.length > 0 && html`<ul class="lista">${equipos.map((e) => html`<li key=${e.id} class="fila"><div class="fila__texto">
        <p class="fila__nombre">${e.nombre || "Sin nombre"}${e.id === este ? html` <span class="nota">(este)</span>` : ""}</p>
        <p class="nota">Desde ${fecha(e.desde).replace(/ a las .*/, "")}, visto <${Tiempo} ts=${e.visto} /></p></div>
      ${e.id !== este && html`<div class="fila__acciones"><${BotonAccion} ocupado=${ocupada("olvidar", e.id)} onClick=${() => mandar("olvidar", { equipo: e.id }, e.nombre || "Sin nombre")}>Olvidar<//></div>`}</li>`)}</ul>`}
  </section>`;
}

function Vigilancia({ d: { vivos, latidos, cortafuegos, simulacro } }) {
  const puesto = (quien, unidad) => (vivos[quien] ? html`Última ronda <${Tiempo} ts=${latidos[quien]} />`
    : html`<${Situacion} nivel="critico">Nadie vigila${latidos[quien] ? ` desde ${fecha(latidos[quien])}` : ""}<//> <button type="button" class="ver-mas" onClick=${() => accionUnidad(unidad, "reiniciar")}>Reiniciar</button>`);
  return html`<section id="vigilancia"><h2>Quién vigila</h2>
    <dl class="datos">
      <dt>La puerta</dt><dd>${puesto("vigia", "rompeolas-vigia.service")}</dd>
      <dt>El servidor por dentro</dt><dd>${puesto("dentro", "rompeolas-dentro.service")}</dd>
      ${cortafuegos !== undefined && html`<dt>Cortafuegos</dt><dd>${cortafuegos ? "Puesto" : html`<${Situacion} nivel="aviso">Sin poner<//>`}</dd>`}
      <dt>Prueba diaria</dt><dd>${!simulacro ? "Todavía ninguna" : simulacro.falla ? html`<${Situacion} nivel="critico">Falló ${fecha(simulacro.momento)}: ${simulacro.falla}<//>` : html`Bien, <${Tiempo} ts=${simulacro.momento} />`}</dd>
    </dl>
    <p class="nota">Cada día alguien de mentira pisa una trampa, para saber que la puerta le cierra.</p>
  </section>`;
}

export function Seguridad() {
  const { datos } = useEstado();
  const { datos: d, mandar, releer, ocupada } = usePuerta();
  const listo = Boolean(d?.webs);
  // Hasta que no llegan los datos no hay a dónde ir.
  useEffect(() => { if (d && location.hash) alSitio(location.hash); }, [Boolean(d)]);
  const simulacros = d && html`<${Simulacros} d=${d} unidades=${datos.unidades} releer=${releer} />`;
  if (d && !listo) {
    return html`<div class="pagina"><${Cabecera} titulo="Seguridad" />
      ${d.activa ? html`<${Vacio} titulo="La puerta de tus webs no contesta.">${d.error || "Acaba de arrancar: prueba en un momento."}<//>`
        : html`<${Vacio} titulo="Tus webs no pasan por ninguna puerta.">Con Rompeolas delante, aquí se ve a quién ha parado y se corta un ataque con un botón. Pon su carpeta en <code>rompeolas</code>, en <code>~/.config/timon/timon.toml</code>.<//>`}${simulacros}</div>`;
  }
  const appDe = (web) => datos.apps.find((a) => host(a.url) === web.dominio) || null;
  const nombreDe = (web) => appDe(web)?.nombre || web.nombre;
  const comun = { d, appDe, nombreDe, mandar, ocupada };
  return html`<div class="pagina">
    <${Cabecera} titulo="Seguridad" acciones=${listo && !d.emergencia && html`<${BotonAccion} icono="candado" clase="boton--peligro" ocupado=${ocupada("emergencia")} onClick=${() => mandar("emergencia")}>Emergencia<//>`}>
      ${listo && html`<${Frase} ...${comun} />`}<//>
    ${listo && html`${d.emergencia && html`<${Pasos} emergencia=${d.emergencia} ...${comun} />`}
      <div class="dos"><${Prevencion} ...${comun} /><${Extincion} ...${comun} /></div>
      ${simulacros}
      <${Fallos} revision=${d.revision} datos=${datos} releer=${releer} />
      <div class="dos">
        <div><${Webs} ...${comun} /><${Vetadas} ...${comun} /></div>
        <div><${Sucesos} ...${comun} /><${Equipos} ...${comun} /><${Vigilancia} ...${comun} /></div>
      </div>`}
  </div>`;
}
