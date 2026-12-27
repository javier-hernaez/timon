// La entrada: una sola contraseña. También crea la primera, desde el propio equipo.
import { html, useState } from "../preact.js";
import { Simbolo } from "../iconos.js";
import { api, cambiar, useEstado } from "../almacen.js";
import { AguaEnCalma } from "../componentes/agua.js";
import { BotonAccion, Senal } from "../componentes/comun.js";
import { seguirAbriendo } from "./abrir.js";

export function Entrar({ alEntrar }) {
  const { sesion, ruta } = useEstado();
  const crear = !sesion.tiene_clave;
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e) => {
    e.preventDefault();
    if (crear && clave !== repetida) return setError("Las dos contraseñas no son iguales.");
    setError("");
    setEnviando(true);
    try {
      await (crear ? api("/api/clave", { metodo: "POST", cuerpo: { nueva: clave } }) : api("/api/entrar", { metodo: "POST", cuerpo: { clave } }));
      if (ruta.vista === "abrir" && seguirAbriendo()) return undefined; // se venía a abrir una app
      cambiar({ sesion: await api("/api/sesion") });
      return alEntrar();
    } catch (fallo) {
      setError(fallo.message);
      setClave("");
      setEnviando(false);
      return document.getElementById("clave")?.focus();
    }
  };

  return html`<div class="entrar">
    <main id="contenido">
      <h1><${Simbolo} />Timón</h1>
      ${crear && !sesion.local ? html`<p>Todavía no hay contraseña. Créala en la terminal del servidor con <code>python3 -m timon clave</code>, o abre esta página desde el propio equipo.</p>`
        : html`<form class="formulario" onSubmit=${enviar}>
          <input type="text" name="usuario" autocomplete="username" value="timon" hidden readonly tabindex="-1" />
          <label class="etiquetado"><span>${crear ? "Elige una contraseña" : sesion.clave_de_centinela ? "Contraseña de Centinela" : "Contraseña"}</span>
            <input id="clave" class="campo" type="password" name="clave" autocomplete=${crear ? "new-password" : "current-password"} autofocus required minlength=${crear ? 16 : undefined} maxlength="1024"
              value=${clave} onInput=${(e) => setClave(e.target.value)} aria-invalid=${error ? "true" : undefined} aria-describedby="error" />
            ${crear && html`<small>16 caracteres o más. Desde aquí se paran y se reinician tus apps: mejor una frase larga.</small>`}</label>
          ${crear && html`<label class="etiquetado"><span>Repítela</span><input class="campo" type="password" autocomplete="new-password" required value=${repetida} onInput=${(e) => setRepetida(e.target.value)} /></label>`}
          <p id="error" class="entrar__error" role="alert">${error && html`<${Senal} nivel="critico" /><span>${error}</span>`}</p>
          <${BotonAccion} tipo="submit" clase="boton--principal" ocupado=${enviando}>${crear ? "Crear y entrar" : "Entrar"}<//>
        </form>`}
    </main>
    <${AguaEnCalma} />
  </div>`;
}
