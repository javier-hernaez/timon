// Lo que ha ido pasando, leído del servidor y agrupado por días.
import { html, useEffect, useRef, useState } from "../preact.js";
import { api, useEstado } from "../almacen.js";
import { Senal, Vacio } from "./comun.js";
import { dia, hora } from "../formato.js";

export function useBitacora({ app = null, limite = 12, nivel = null } = {}) {
  const { ultimoEvento } = useEstado();
  const [eventos, setEventos] = useState(null);
  const [hayMas, setHayMas] = useState(false);
  const filtro = `${app} ${nivel} ${limite}`;
  const puesto = useRef(null);
  const pedir = (antes) => {
    const p = new URLSearchParams({ limite });
    if (app) p.set("app", app);
    if (nivel) p.set("nivel", nivel);
    if (antes) p.set("antes", antes);
    return api(`/api/bitacora?${p}`).then((d) => d.eventos);
  };
  useEffect(() => {
    let vivo = true;
    pedir().then((primeros) => {
      if (!vivo) return;
      const otroFiltro = puesto.current !== filtro;
      puesto.current = filtro;
      if (otroFiltro) setHayMas(primeros.length >= limite);
      // Lo nuevo se pone encima sin perder los más antiguos que ya se hubieran pedido.
      setEventos((antes) => (otroFiltro || !primeros.length ? primeros : [...primeros, ...antes.filter((e) => e.id < primeros.at(-1).id)]));
    }).catch(() => vivo && setEventos((antes) => antes || []));
    return () => { vivo = false; };
  }, [filtro, ultimoEvento?.id]);
  const cargarMas = async () => {
    const mas = await pedir(eventos.at(-1)?.id);
    setHayMas(mas.length >= limite);
    setEventos([...eventos, ...mas]);
  };
  return { eventos, hayMas, cargarMas };
}

function extra(d) {
  if (d?.asunto) return `«${d.asunto}»`;
  if (d?.contenedores) return d.contenedores.join(", ");
  return d?.error || (d?.prs ? d.prs.slice(0, 3).join(", ") : null);
}

export function ListaEventos({ eventos, conDias = true, vacio = "Todavía no ha pasado nada que contar." }) {
  if (!eventos) return html`<p class="cargando">Leyendo la bitácora…</p>`;
  if (!eventos.length) return html`<${Vacio} titulo=${vacio} />`;
  const dias = [];
  for (const evento of eventos) {
    const cual = dia(evento.ts);
    if (dias.at(-1)?.cual !== cual) dias.push({ cual, eventos: [] });
    dias.at(-1).eventos.push(evento);
  }
  const linea = (e) => html`<li key=${e.id} class=${`evento evento--${e.nivel}`}>
    <time class="evento__hora">${hora(e.ts)}</time>
    <span class="evento__texto">${(e.nivel === "critico" || e.nivel === "aviso") && html`<${Senal} nivel=${e.nivel} /> `}${e.texto}${extra(e.detalle) && html`<small>${extra(e.detalle)}</small>`}</span>
  </li>`;
  if (!conDias) return html`<ul class="eventos">${eventos.map(linea)}</ul>`;
  return html`${dias.map((d) => html`<section class="jornada" key=${d.cual + d.eventos[0].id}><h3>${d.cual}</h3><ul class="eventos">${d.eventos.map(linea)}</ul></section>`)}`;
}
