// Pantalla de entrada (y de creación de la primera clave desde el propio equipo).
import { html, useState } from "../preact.js";
import { Simbolo } from "../iconos.js";
import { api, cambiar, estado } from "../almacen.js";

export function Entrar({ alEntrar }) {
  const crear = !estado.sesion?.tiene_clave;
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e) => {
    e.preventDefault();
    setError("");
    if (crear && clave !== repetida) {
      setError("Las dos claves no coinciden.");
      return;
    }
    setEnviando(true);
    try {
      if (crear) await api("/api/clave", { metodo: "POST", cuerpo: { nueva: clave } });
      else await api("/api/entrar", { metodo: "POST", cuerpo: { clave } });
      const sesion = await api("/api/sesion");
      cambiar({ sesion });
      alEntrar();
    } catch (err) {
      setError(err.message);
      setClave("");
    } finally {
      setEnviando(false);
    }
  };

  return html`<main class="entrar">
    <div class="entrar__caja">
      <div class="entrar__marca"><${Simbolo} clase="" /><span>Timón</span></div>
      ${crear && !estado.sesion?.local
        ? html`<p class="entrar__nota">Todavía no hay clave. Créala en el servidor con <code>python3 -m timon clave</code> o abre esta página desde el propio equipo.</p>`
        : html`<form onSubmit=${enviar} class="hoja" style=${{ padding: "24px" }}>
          <label for="clave">${crear ? "Elige una clave" : "Clave"}</label>
          <input id="clave" class="entrada" type="password" autocomplete=${crear ? "new-password" : "current-password"} autofocus required
            minlength=${crear ? 16 : undefined} value=${clave} onInput=${(e) => setClave(e.target.value)} />
          ${crear && html`<label for="repetida">Repítela</label>
            <input id="repetida" class="entrada" type="password" autocomplete="new-password" required value=${repetida} onInput=${(e) => setRepetida(e.target.value)} />
            <p class="entrar__nota">Al menos 16 caracteres y difícil de adivinar. Desde aquí se pueden reiniciar contenedores y servicios, así que mejor una frase larga.</p>`}
          <p class="entrar__error" role="alert">${error}</p>
          <button type="submit" class="boton boton--primario" disabled=${enviando || !clave}>${crear ? "Crear clave y entrar" : "Entrar"}</button>
        </form>`}
    </div>
  </main>`;
}
