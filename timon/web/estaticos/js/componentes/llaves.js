// Las llaves de acceso: la lista de Ajustes, el diálogo para añadir una, los códigos de recuperación y el «confirma que eres tú».
import { html, useState } from "../preact.js";
import { api, avisar, cambiar, useEstado } from "../almacen.js";
import { anadirLlave, conConfirmacion, firmar, hayLlaves } from "../llaves.js";
import { navegador } from "../formato.js";
import { BotonAccion, Dialogo, Senal, Tiempo, confirmar, copiar, useAccion } from "./comun.js";

export function CamposClave({ conCodigo, etiqueta = "Contraseña", clave, setClave, codigo, setCodigo, error, autofocus = true }) {
  return html`<input type="text" name="usuario" autocomplete="username" value="timon" hidden readonly tabindex="-1" />
    <label class="etiquetado"><span>${etiqueta}</span>
      <input id="clave" class="campo" type="password" name="clave" autocomplete="current-password" autofocus=${autofocus} required maxlength="1024"
        value=${clave} onInput=${(e) => setClave(e.target.value)} aria-invalid=${error ? "true" : undefined} aria-describedby="error" /></label>
    ${conCodigo && html`<label class="etiquetado"><span>Código de recuperación</span>
      <input class="campo mono" type="text" name="codigo" autocomplete="off" autocapitalize="none" spellcheck=${false} required maxlength="40" value=${codigo} onInput=${(e) => setCodigo(e.target.value)} />
      <small>Uno de los diez que te dio Timón al añadir la llave. Cada uno vale una vez.</small></label>`}`;
}

export function ErrorEntrada({ error }) {
  return html`<p id="error" class="entrar__error" role="alert">${error && html`<${Senal} nivel="critico" /><span>${error}</span>`}</p>`;
}

// Antes de algo delicado: la llave, o la contraseña si no hay ninguna.
export function ConfirmarIdentidad() {
  const { confirmando, sesion } = useEstado();
  return confirmando ? html`<${Confirmar} key="confirmar" confirmando=${confirmando} sesion=${sesion} />` : null;
}

function Confirmar({ confirmando, sesion }) {
  const conLlave = sesion.pide_llave && hayLlaves();
  const [escribir, setEscribir] = useState(!conLlave);
  const [clave, setClave] = useState("");
  const [codigo, setCodigo] = useState("");
  const [error, setError] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const cerrar = () => { cambiar({ confirmando: null }); confirmando.mal(Object.assign(new Error("Cancelado."), { name: "AbortError" })); };
  const enviar = async (cuerpo) => {
    setError("");
    setOcupado(true);
    try {
      await api("/api/confirmar", { metodo: "POST", cuerpo: await cuerpo() });
      cambiar({ confirmando: null });
      confirmando.bien();
    } catch (fallo) {
      setError(fallo.message);
      setClave("");
      setOcupado(false);
    }
  };
  return html`<${Dialogo} titulo="Confirma que eres tú" clase="dialogo--pregunta" alCerrar=${cerrar}>
    <p>Vas a cambiar cómo se entra en Timón.</p>
    ${escribir ? html`<form class="formulario" onSubmit=${(e) => { e.preventDefault(); enviar(async () => ({ clave, codigo })); }}>
        <${CamposClave} conCodigo=${sesion.pide_llave} etiqueta=${sesion.clave_de_centinela ? "Contraseña de Centinela" : "Contraseña"} ...${{ clave, setClave, codigo, setCodigo, error }} />
        <${ErrorEntrada} error=${error} />
        <div class="dialogo__pie"><button type="button" class="boton" onClick=${cerrar}>Cancelar</button><${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado}>Confirmar<//></div>
      </form>`
      : html`<${ErrorEntrada} error=${error} />
        <div class="dialogo__pie"><button type="button" class="boton" onClick=${() => { setError(""); setEscribir(true); }}>Usar la contraseña</button>
          <${BotonAccion} icono="llave" clase="boton--principal" autofocus ocupado=${ocupado} onClick=${() => enviar(() => firmar("/api/confirmar"))}>Usar la llave<//></div>`}
  <//>`;
}

function Codigos({ codigos, alCerrar }) {
  return html`<${Dialogo} titulo="Guarda estos códigos" alCerrar=${alCerrar}>
    <p>Si pierdes la llave, entrarás con la contraseña y uno de ellos. Cada uno vale una vez. Guárdalos en tu gestor de contraseñas o en papel: <strong>no se vuelven a enseñar</strong>.</p>
    <ul class="codigos">${codigos.map((c) => html`<li key=${c}>${c}</li>`)}</ul>
    <div class="dialogo__pie"><${BotonAccion} icono="copiar" onClick=${() => copiar(codigos.join("\n"))}>Copiar<//>
      <button type="button" class="boton boton--principal" onClick=${alCerrar}>Ya los he guardado</button></div>
  <//>`;
}

function NuevaLlave({ alCerrar, alTerminar }) {
  const [nombre, setNombre] = useState(navegador(navigator.userAgent));
  const [error, setError] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const crear = async (e) => {
    e.preventDefault();
    setError("");
    setOcupado(true);
    try {
      alTerminar(await anadirLlave(nombre));
    } catch (fallo) {
      setError(fallo.message);
      setOcupado(false);
    }
  };
  return html`<${Dialogo} titulo="Añadir una llave de acceso" alCerrar=${alCerrar}>
    <form class="formulario" onSubmit=${crear}>
      <p>Tu equipo te pedirá la cara, la huella o el PIN. También puedes elegir el móvil o una llave física.</p>
      <label class="etiquetado"><span>Nombre</span><input class="campo" required maxlength="60" autofocus value=${nombre} onInput=${(e) => setNombre(e.target.value)} />
        <small>Para reconocerla en la lista.</small></label>
      <${ErrorEntrada} error=${error} />
      <div class="dialogo__pie"><button type="button" class="boton" onClick=${alCerrar}>Cancelar</button><${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${ocupado}>Crear la llave<//></div>
    </form>
  <//>`;
}

export function Llaves({ llaves, codigos: quedan, recargar }) {
  const [nueva, setNueva] = useState(false);
  const [codigos, setCodigos] = useState(null);
  const [ocupado, lanzar] = useAccion();
  // Se pide el reto para saber ya si hay que confirmar: el diálogo del nombre no debe abrirse para luego decir que no.
  const empezar = () => lanzar("nueva", () => conConfirmacion(() => api("/api/llaves/reto", { metodo: "POST" })).then(() => setNueva(true)));
  const terminar = async (resultado) => {
    setNueva(false);
    if (resultado.codigos) setCodigos(resultado.codigos);
    else avisar("Llave añadida.");
    await recargar();
  };
  const quitar = async (llave) => {
    const ultima = llaves.length === 1;
    if (!await confirmar({ titulo: `¿Quitar «${llave.nombre}»?`, boton: "Quitar", peligro: true, texto: "Dejará de valer para entrar en Timón. Bórrala también de tu equipo o de tu gestor de contraseñas.",
      alerta: ultima ? "Es la única: desde internet volverá a bastar la contraseña." : null })) return;
    await lanzar(llave.id, () => conConfirmacion(() => api(`/api/llaves/${llave.id}`, { metodo: "DELETE" })).then(recargar), { exito: "Llave quitada." });
  };
  const otros = async () => {
    if (!await confirmar({ titulo: "¿Crear códigos nuevos?", texto: "Los que tengas guardados dejarán de valer.", boton: "Crear códigos" })) return;
    await lanzar("codigos", () => conConfirmacion(() => api("/api/llaves/codigos", { metodo: "POST" })).then((r) => setCodigos(r.codigos)).then(recargar));
  };
  return html`<section id="llaves"><h2>Llaves de acceso</h2>
    ${llaves.length ? html`<p>Desde internet se entra con una de estas llaves. La contraseña sola únicamente vale en el propio servidor.</p>`
      : html`<p>Entra con la cara, la huella o el PIN de tu móvil o tu ordenador. En cuanto añadas una llave, la contraseña sola dejará de valer desde internet: aunque alguien la consiga, no podrá entrar.</p>`}
    ${llaves.length > 0 && html`<ul class="lista">${llaves.map((l) => html`<li key=${l.id} class="fila"><div class="fila__texto">
      <p class="fila__nombre">${l.nombre}</p>
      <p class="nota">${l.aqui ? "" : `Para ${l.para}. `}Creada <${Tiempo} ts=${l.creada} />${l.usada ? html`, usada <${Tiempo} ts=${l.usada} />` : ", sin usar"}</p></div>
      <div class="fila__acciones"><${BotonAccion} ocupado=${ocupado === l.id} onClick=${() => quitar(l)}>Quitar<//></div></li>`)}</ul>`}
    ${hayLlaves() ? html`<p><${BotonAccion} icono="llave" clase=${llaves.length ? "" : "boton--principal"} ocupado=${ocupado === "nueva"} onClick=${empezar}>${llaves.length ? "Añadir otra" : "Añadir una llave"}<//></p>`
      : html`<p class="nota">Este navegador no admite llaves de acceso. Ábrelo con https o desde otro navegador.</p>`}
    ${llaves.length > 0 && html`<div class="ajuste"><div><p>Códigos de recuperación</p><p class="nota">${quedan ? `Quedan ${quedan} sin usar.` : "No queda ninguno."} Sirven para entrar si pierdes la llave.</p></div>
      <${BotonAccion} ocupado=${ocupado === "codigos"} onClick=${otros}>Crear otros<//></div>`}
    ${nueva && html`<${NuevaLlave} alCerrar=${() => setNueva(false)} alTerminar=${terminar} />`}
    ${codigos && html`<${Codigos} codigos=${codigos} alCerrar=${() => setCodigos(null)} />`}
  </section>`;
}
