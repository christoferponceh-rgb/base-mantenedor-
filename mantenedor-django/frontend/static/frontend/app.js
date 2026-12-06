/*
 * SPA del Mantenedor de Calificaciones Tributarias (HTML + JavaScript sin frameworks).
 *
 * Estructura del archivo:
 *   1. Utilidades (escapar HTML, aritmética exacta de 8 decimales, avisos)
 *   2. Cliente de la API (agrega el token JWT y lo renueva si vence)
 *   3. Enrutador por "#ruta" y menú según el rol
 *   4. Pantallas: login, catálogo, formulario, carga masiva, bitácora, consultas del auditor
 *
 * La validación aquí es solo una AYUDA visual: el servidor vuelve a validar todo.
 */
"use strict";

/* ===================== 1. Utilidades ===================== */
const $ = (sel, raiz = document) => raiz.querySelector(sel);
const NUMEROS = Array.from({ length: 30 }, (_, i) => i + 8);          // 8..37
const BASE = NUMEROS.filter((n) => n <= 19);                            // 8..19
const dos = (n) => String(n).padStart(2, "0");

function esc(valor) {
  return String(valor ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* Convierte "0.12345678" a un entero BigInt en unidades de 1e-8, sin errores de
   punto flotante. Devuelve null si el texto no es un número válido con ≤ 8 decimales. */
function aUnidades(texto) {
  const t = String(texto ?? "").trim().replace(",", ".");
  if (t === "") return 0n;
  const m = /^(\d+)(?:\.(\d{0,8}))?$/.exec(t);
  if (!m) return null;
  return BigInt(m[1]) * 100000000n + BigInt((m[2] || "").padEnd(8, "0"));
}
function deUnidades(u) {
  const s = u.toString().padStart(9, "0");
  return s.slice(0, -8) + "." + s.slice(-8);
}

function aviso(mensaje, tipo = "error") {
  const el = $("#aviso");
  el.className = "aviso " + tipo;
  el.textContent = mensaje;
  window.scrollTo({ top: 0, behavior: "smooth" });
}
let conservarAviso = false;  // true = el próximo cambio de pantalla mantiene el aviso (ej. "guardada")
function limpiarAviso() { $("#aviso").className = "aviso oculto"; }

/* Texto de un error de la API (formato RFC 7807). */
function textoError(e) {
  if (!e || !e.cuerpo) return e?.message || "Error inesperado.";
  const c = e.cuerpo;
  let t = `${c.detail || c.title} (${c.codigo || c.status})`;
  if (c.diagnostico && c.codigo === "ERR_SUM_EXCEEDED") t += ` — suma ${c.diagnostico.suma_obtenida}, exceso ${c.diagnostico.exceso}`;
  if (c.diagnostico && c.diagnostico.errores) t += " — " + JSON.stringify(c.diagnostico.errores);
  return t;
}

function fechaLocal(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("es-CL");
}

/* ===================== 2. Cliente de la API ===================== */
const Sesion = {
  get access() { return sessionStorage.getItem("access"); },
  get refresh() { return sessionStorage.getItem("refresh"); },
  get usuario() { try { return JSON.parse(sessionStorage.getItem("usuario")); } catch { return null; } },
  guardar(d) {
    if (d.access) sessionStorage.setItem("access", d.access);
    if (d.refresh) sessionStorage.setItem("refresh", d.refresh);
    if (d.usuario) sessionStorage.setItem("usuario", JSON.stringify(d.usuario));
  },
  cerrar() { sessionStorage.clear(); },
};

class ErrorApi extends Error {
  constructor(estado, cuerpo) { super(cuerpo?.detail || `Error ${estado}`); this.estado = estado; this.cuerpo = cuerpo; }
}

async function api(ruta, { metodo = "GET", cuerpo = null, formulario = null, crudo = false, reintento = true } = {}) {
  const cabeceras = {};
  if (Sesion.access) cabeceras.Authorization = "Bearer " + Sesion.access;
  if (cuerpo) cabeceras["Content-Type"] = "application/json";
  const resp = await fetch("/api/v1/" + ruta, {
    method: metodo, headers: cabeceras,
    body: formulario || (cuerpo ? JSON.stringify(cuerpo) : null),
  });
  // Token vencido: se pide uno nuevo con el refresh token (ERR_AUTH_EXPIRED_TOKEN).
  if (resp.status === 401 && reintento && Sesion.refresh && ruta !== "auth/login/") {
    const r = await fetch("/api/v1/auth/refresh/", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: Sesion.refresh }),
    });
    if (r.ok) { Sesion.guardar(await r.json()); return api(ruta, { metodo, cuerpo, formulario, crudo, reintento: false }); }
    Sesion.cerrar(); ir("#login");
    throw new ErrorApi(401, { detail: "Su sesión expiró. Ingrese nuevamente.", codigo: "ERR_AUTH_EXPIRED_TOKEN" });
  }
  if (crudo && resp.ok) return resp;
  if (resp.status === 204) return null;
  const datos = await resp.json().catch(() => null);
  if (!resp.ok) throw new ErrorApi(resp.status, datos);
  return datos;
}

async function descargar(ruta, nombre) {
  try {
    const resp = await api(ruta, { crudo: true });
    const blob = await resp.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = nombre;
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { aviso(textoError(e)); }
}

/* ===================== 3. Enrutador y menú ===================== */
const RUTAS = {
  login: { pantalla: pantallaLogin, publica: true },
  catalogo: { pantalla: pantallaCatalogo, titulo: "Calificaciones", roles: ["CORREDOR", "ADMIN_NUAM", "AUDITOR"] },
  nueva: { pantalla: () => pantallaFormulario(null), titulo: "Nueva calificación", roles: ["CORREDOR", "ADMIN_NUAM"] },
  editar: { pantalla: (id) => pantallaFormulario(id), roles: ["CORREDOR", "ADMIN_NUAM"] },
  ver: { pantalla: (id) => pantallaFormulario(id, true), roles: ["CORREDOR", "ADMIN_NUAM", "AUDITOR"] },
  carga: { pantalla: pantallaCarga, titulo: "Carga masiva", roles: ["CORREDOR", "ADMIN_NUAM"] },
  bitacora: { pantalla: pantallaBitacora, titulo: "Bitácora", roles: ["CORREDOR", "ADMIN_NUAM", "AUDITOR"] },
  consultas: { pantalla: pantallaConsultas, titulo: "Consultas del auditor", roles: ["ADMIN_NUAM"] },
};

function dibujarMenu(actual) {
  const u = Sesion.usuario;
  const menu = $("#menu");
  if (!u) { menu.classList.add("oculto"); $("#sesion").classList.add("oculto"); return; }
  menu.innerHTML = Object.entries(RUTAS)
    .filter(([, r]) => r.titulo && r.roles.includes(u.rol))
    .map(([k, r]) => `<a href="#${k}" class="${k === actual ? "activo" : ""}">${esc(r.titulo)}</a>`).join("");
  menu.classList.remove("oculto");
  $("#sesion").classList.remove("oculto");
  $("#sesion-usuario").textContent = `${u.nombre} · ${u.rol_nombre} · ${u.institucion_nombre}`;
}

function navegar() {
  const [nombre, param] = (location.hash.replace("#", "") || "catalogo").split("/");
  const ruta = RUTAS[nombre] || RUTAS.catalogo;
  if (!ruta.publica && !Sesion.access) { location.hash = "#login"; return; }
  if (ruta.roles && !ruta.roles.includes(Sesion.usuario?.rol)) { location.hash = "#catalogo"; return; }
  if (!conservarAviso) limpiarAviso();
  conservarAviso = false;
  dibujarMenu(nombre);
  ruta.pantalla(param);
}

/* Cambia de pantalla. Si la ruta no cambia, el evento hashchange no se dispara y se redibuja a mano. */
function ir(hash) {
  if (location.hash === hash) navegar(); else location.hash = hash;
}

window.addEventListener("hashchange", navegar);
document.addEventListener("DOMContentLoaded", () => {
  $("#btn-salir").addEventListener("click", () => { Sesion.cerrar(); ir("#login"); });
  navegar();
});

let cacheMercados = null;
async function mercados() {
  if (!cacheMercados) cacheMercados = await api("catalogo/mercados/");
  return cacheMercados;
}
const opcionesMercado = (lista, sel = "", conTodos = true) =>
  (conTodos ? `<option value="">Todos</option>` : "") +
  lista.map((m) => `<option value="${esc(m.codigo_mercado)}" ${m.codigo_mercado === sel ? "selected" : ""}>${esc(m.codigo_mercado)} - ${esc(m.nombre)}</option>`).join("");

/* ===================== 4. Pantallas ===================== */

/* ---- Login ---- */
function pantallaLogin() {
  $("#contenido").innerHTML = `
    <div class="panel login">
      <h1>Ingresar</h1>
      <form id="f-login">
        <div class="campo"><label for="l-user">Usuario</label><input id="l-user" autocomplete="username" required></div>
        <div class="campo"><label for="l-pass">Contraseña</label><input id="l-pass" type="password" autocomplete="current-password" required></div>
        <button class="btn" type="submit">Ingresar</button>
      </form>
    </div>`;
  $("#f-login").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      const d = await api("auth/login/", { metodo: "POST", cuerpo: { username: $("#l-user").value, password: $("#l-pass").value } });
      Sesion.guardar(d);
      ir("#catalogo");
    } catch (e) { aviso(textoError(e)); }
  });
}

/* ---- Catálogo (HU-01, HU-05) ---- */
let filtrosCatalogo = { pagina: 1 };

async function pantallaCatalogo() {
  const u = Sesion.usuario;
  const ms = await mercados();
  const f = filtrosCatalogo;
  $("#contenido").innerHTML = `
    <div class="panel">
      <h1>Calificaciones tributarias</h1>
      <form id="f-filtros" class="fila">
        <div class="campo"><label>Ejercicio</label><input name="ejercicio" type="number" min="2000" max="2100" value="${esc(f.ejercicio || "")}"></div>
        <div class="campo"><label>Mercado</label><select name="mercado">${opcionesMercado(ms, f.mercado)}</select></div>
        <div class="campo"><label>Instrumento</label><input name="instrumento" value="${esc(f.instrumento || "")}"></div>
        <div class="campo"><label>Origen</label><select name="origen">
          <option value="">Todos</option><option value="BOLSA" ${f.origen === "BOLSA" ? "selected" : ""}>Bolsa</option>
          <option value="CORREDOR" ${f.origen === "CORREDOR" ? "selected" : ""}>Corredor</option></select></div>
        <div class="campo"><label>Pago desde</label><input name="fecha_desde" type="date" value="${esc(f.fecha_desde || "")}"></div>
        <div class="campo"><label>Pago hasta</label><input name="fecha_hasta" type="date" value="${esc(f.fecha_hasta || "")}"></div>
        <button class="btn" type="submit">Buscar</button>
        ${u.rol !== "AUDITOR" ? `<a class="btn btn-sec" href="#nueva">+ Nueva calificación</a>` : ""}
      </form>
      ${u.rol === "CORREDOR" ? `<p class="ayuda">Ve los datos de la Bolsa y los de su corredora. Si su corredora tiene su propia versión de un evento, se muestra la suya (precedencia local).</p>` : ""}
    </div>
    <div class="panel"><div id="grilla" class="tabla-cont">Cargando…</div><div id="paginas" class="paginacion"></div></div>`;
  $("#f-filtros").addEventListener("submit", (ev) => {
    ev.preventDefault();
    filtrosCatalogo = Object.fromEntries(new FormData(ev.target).entries());
    filtrosCatalogo.pagina = 1;
    cargarGrilla();
  });
  cargarGrilla();
}

async function cargarGrilla() {
  const f = filtrosCatalogo;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v && k !== "pagina") params.set(k, v);
  params.set("page", f.pagina || 1);
  try {
    const d = await api("calificaciones/?" + params.toString());
    const filas = d.results.map((c) => `
      <tr class="clic" data-id="${c.id}" data-editar="${c.puede_editar}">
        <td>${esc(c.ejercicio)}</td><td>${esc(c.mercado)}</td>
        <td>${esc(c.instrumento)}${c.instrumento_inscrito ? "" : " <span class='etiqueta et-corredor'>no inscrito</span>"}</td>
        <td>${esc(c.fecha_pago)}</td><td>${esc(c.descripcion)}</td><td class="num">${esc(c.secuencia_evento)}</td>
        <td><span class="etiqueta ${c.origen === "Bolsa" ? "et-bolsa" : "et-corredor"}">${esc(c.origen)}</span>
            ${Sesion.usuario.rol !== "CORREDOR" ? esc(c.propietario) : ""}</td>
        <td>${esc(c.metodo_actualizacion_nombre)}</td>
        <td class="num">${esc(c.factores.factor_08)}</td><td class="num">${esc(c.suma_8_19)}</td>
        <td>${esc(fechaLocal(c.modificado_en))}</td>
      </tr>`).join("");
    $("#grilla").innerHTML = d.count === 0 ? "<p>No hay calificaciones con esos filtros.</p>" : `
      <table><thead><tr><th>Ejercicio</th><th>Mercado</th><th>Instrumento</th><th>Fecha pago</th><th>Descripción</th>
      <th class="num">Secuencia</th><th>Origen</th><th>Método</th><th class="num">Factor 8</th><th class="num">Suma 8-19</th><th>Última modificación</th></tr></thead>
      <tbody>${filas}</tbody></table>`;
    $("#grilla").querySelectorAll("tr.clic").forEach((tr) =>
      tr.addEventListener("click", () => { location.hash = (tr.dataset.editar === "true" ? "#editar/" : "#ver/") + tr.dataset.id; }));
    const pag = f.pagina || 1;
    $("#paginas").innerHTML = `<span>${d.count} registro(s)</span>
      <button class="btn btn-sec btn-chico" ${d.previous ? "" : "disabled"} id="p-ant">Anterior</button>
      <span>Página ${pag}</span>
      <button class="btn btn-sec btn-chico" ${d.next ? "" : "disabled"} id="p-sig">Siguiente</button>`;
    $("#p-ant").onclick = () => { f.pagina = pag - 1; cargarGrilla(); };
    $("#p-sig").onclick = () => { f.pagina = pag + 1; cargarGrilla(); };
  } catch (e) { $("#grilla").innerHTML = ""; aviso(textoError(e)); }
}

/* ---- Formulario: alta, edición y consulta (HU-02, HU-03, HU-04, HU-05) ---- */
async function pantallaFormulario(id, soloLectura = false) {
  const u = Sesion.usuario;
  const ms = await mercados();
  let c = null;
  if (id) {
    try { c = await api(`calificaciones/${id}/`); } catch (e) { aviso(textoError(e)); return; }
    if (!c.puede_editar) soloLectura = true;
  }
  const modoInicial = c ? (c.montos ? "MONTOS" : "FACTORES") : "MONTOS";
  const ro = soloLectura ? "disabled" : "";
  const titulo = soloLectura ? "Detalle de calificación" : c ? "Modificar calificación" : "Nueva calificación";

  $("#contenido").innerHTML = `
    <div class="panel">
      <h1>${titulo}</h1>
      ${c ? `<p class="ayuda">Dueño: ${esc(c.propietario_nombre)} (${esc(c.origen)}) · versión ${esc(c.version)} ·
        ${esc(c.metodo_actualizacion_nombre)} · modificada ${esc(fechaLocal(c.modificado_en))} por ${esc(c.modificado_por)}</p>` : ""}
      <form id="f-cal">
        <div class="fila">
          <div class="campo"><label>Ejercicio *</label><input name="ejercicio" type="number" min="2000" max="2100" required value="${esc(c?.ejercicio || new Date().getFullYear())}" ${ro}></div>
          <div class="campo"><label>Mercado *</label><select name="mercado" required ${ro}>${opcionesMercado(ms, c?.mercado || "", false)}</select></div>
          <div class="campo"><label>Instrumento *</label><input name="instrumento" list="lista-instr" required value="${esc(c?.instrumento || "")}" ${ro}><datalist id="lista-instr"></datalist></div>
          <div class="campo"><label>Fecha de pago *</label><input name="fecha_pago" type="date" required value="${esc(c?.fecha_pago || "")}" ${ro}></div>
          <div class="campo"><label>Secuencia de evento *</label><input name="secuencia_evento" type="number" min="1" required value="${esc(c?.secuencia_evento || "")}" ${ro}></div>
        </div>
        <div class="fila" style="margin-top:10px">
          <div class="campo"><label>Descripción</label><input name="descripcion" maxlength="50" value="${esc(c?.descripcion || "")}" ${ro}></div>
          <div class="campo"><label>Dividendo</label><input name="numero_dividendo" type="number" min="0" value="${esc(c?.numero_dividendo ?? 0)}" ${ro}></div>
          <div class="campo"><label>Tipo de sociedad</label><select name="tipo_sociedad" ${ro}>
            <option value="">—</option><option value="A" ${c?.tipo_sociedad === "A" ? "selected" : ""}>A - Abierta</option>
            <option value="C" ${c?.tipo_sociedad === "C" ? "selected" : ""}>C - Cerrada</option></select></div>
          ${!c && !soloLectura ? `
          <div class="campo"><label><input type="checkbox" name="instrumento_no_inscrito" id="chk-noinsc">
            ${u.rol === "CORREDOR" ? "Instrumento no inscrito en la Bolsa (secuencia &gt; 10.000)" : "Instrumento nuevo (se inscribe en la Bolsa)"}</label></div>
          <div class="campo oculto" id="c-desc-instr"><label>Descripción del instrumento</label><input name="descripcion_instrumento" maxlength="120"></div>` : ""}
        </div>
        <div class="fila" style="margin-top:14px">
          <div class="campo"><label>Ingresar por</label><select id="modo" ${ro}>
            <option value="MONTOS" ${modoInicial === "MONTOS" ? "selected" : ""}>Montos (el sistema calcula los factores)</option>
            <option value="FACTORES" ${modoInicial === "FACTORES" ? "selected" : ""}>Factores directamente</option></select></div>
        </div>
        <div id="estado-suma" class="estado-suma suma-ok"></div>
        <div class="grilla-factores" id="grilla-factores"></div>
        ${soloLectura ? "" : `
        <div class="fila" style="margin-top:14px">
          <button type="button" class="btn btn-sec" id="btn-calcular">Calcular</button>
          <button type="submit" class="btn" id="btn-guardar">Guardar</button>
          <a class="btn btn-sec" href="#catalogo">Cancelar</a>
          ${c ? `<button type="button" class="btn btn-peligro" id="btn-eliminar">Eliminar</button>` : ""}
        </div>`}
        ${soloLectura ? `<div class="fila" style="margin-top:14px"><a class="btn btn-sec" href="#catalogo">Volver</a></div>` : ""}
      </form>
    </div>
    ${c ? `<div class="panel"><h2>Historial de versiones</h2><div id="historial" class="tabla-cont">Cargando…</div></div>` : ""}`;

  // Celdas de montos y factores (factores 8 a 19 destacados: son la base).
  $("#grilla-factores").innerHTML = NUMEROS.map((n) => `
    <div class="factor ${BASE.includes(n) ? "base" : ""}">
      <span class="n">Col. ${n}${n >= 34 ? "*" : ""}</span>
      <input class="monto" data-n="${n}" placeholder="monto" inputmode="decimal" value="${esc(c?.montos?.["monto_" + dos(n)] ?? "")}" ${ro}>
      <input class="factor-in" data-n="${n}" placeholder="0.00000000" inputmode="decimal" value="${esc(c?.factores?.["factor_" + dos(n)] ?? "0.00000000")}" ${ro}>
    </div>`).join("") + `<p class="ayuda" style="grid-column:1/-1">Columnas 8 a 19 (en azul): base del dividendo, su suma no puede superar 1. *Columnas 34 a 37: etiquetas genéricas.</p>`;

  const form = $("#f-cal");
  const modoSel = $("#modo");
  let calculado = !!(c && c.montos);

  function aplicarModo() {
    const montos = modoSel.value === "MONTOS";
    form.querySelectorAll("input.monto").forEach((i) => { i.classList.toggle("oculto", !montos); });
    form.querySelectorAll("input.factor-in").forEach((i) => { i.readOnly = montos || soloLectura; });
    const bc = $("#btn-calcular"); if (bc) bc.classList.toggle("oculto", !montos);
    revisarSuma();
  }

  // Indicador en tiempo real de la suma 8-19 (ERR_SUM_EXCEEDED). Usa BigInt: sin errores de redondeo.
  function revisarSuma() {
    let suma = 0n, invalido = false;
    form.querySelectorAll("input.factor-in").forEach((i) => {
      const u8 = aUnidades(i.value);
      const malo = u8 === null || u8 > 100000000n;
      i.classList.toggle("invalido", malo);
      if (malo) invalido = true;
      else if (BASE.includes(Number(i.dataset.n))) suma += u8;
    });
    const el = $("#estado-suma");
    const excede = suma > 100000000n;
    el.className = "estado-suma " + (excede || invalido ? "suma-error" : "suma-ok");
    el.textContent = invalido
      ? "Hay factores con formato inválido: use números entre 0 y 1 con hasta 8 decimales."
      : excede ? `Suma factores 8–19: ${deUnidades(suma)} — supera 1.00000000 (ERR_SUM_EXCEEDED). No se puede guardar.`
               : `Suma factores 8–19: ${deUnidades(suma)} (máximo 1.00000000)`;
    const bg = $("#btn-guardar");
    if (bg) bg.disabled = excede || invalido || (modoSel.value === "MONTOS" && !calculado);
  }

  modoSel.addEventListener("change", aplicarModo);
  form.querySelectorAll("input.factor-in").forEach((i) => i.addEventListener("input", revisarSuma));
  form.querySelectorAll("input.monto").forEach((i) => i.addEventListener("input", () => { calculado = false; revisarSuma(); }));
  const chk = $("#chk-noinsc");
  if (chk) chk.addEventListener("change", () => $("#c-desc-instr").classList.toggle("oculto", !chk.checked));

  // Lista de instrumentos del mercado elegido (ayuda para escribir).
  async function cargarInstrumentos() {
    const lista = await api("catalogo/instrumentos/?mercado=" + encodeURIComponent(form.mercado.value)).catch(() => []);
    $("#lista-instr").innerHTML = lista.map((i) => `<option value="${esc(i.codigo_instrumento)}">${esc(i.descripcion)}${i.inscrito ? "" : " (no inscrito)"}</option>`).join("");
  }
  form.mercado.addEventListener("change", cargarInstrumentos);
  cargarInstrumentos();

  const leerMontos = () => Object.fromEntries([...form.querySelectorAll("input.monto")].map((i) => ["monto_" + dos(i.dataset.n), i.value.trim()]));
  const leerFactores = () => Object.fromEntries([...form.querySelectorAll("input.factor-in")].map((i) => ["factor_" + dos(i.dataset.n), i.value.trim()]));

  const bc = $("#btn-calcular");
  if (bc) bc.addEventListener("click", async () => {
    try {
      const r = await api("calificaciones/calcular/", { metodo: "POST", cuerpo: { montos: leerMontos() } });
      form.querySelectorAll("input.factor-in").forEach((i) => { i.value = r.factores["factor_" + dos(i.dataset.n)]; });
      calculado = true;
      revisarSuma();
      if (r.avisos.length) aviso(r.avisos.map((a) => a.mensaje).join(" "), "info"); else limpiarAviso();
    } catch (e) { aviso(textoError(e)); }
  });

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const d = Object.fromEntries(new FormData(form).entries());
    const cuerpo = {
      ejercicio: Number(d.ejercicio), mercado: d.mercado, instrumento: d.instrumento.trim().toUpperCase(),
      secuencia_evento: Number(d.secuencia_evento), fecha_pago: d.fecha_pago, descripcion: d.descripcion,
      numero_dividendo: Number(d.numero_dividendo || 0), tipo_sociedad: d.tipo_sociedad, modo: modoSel.value,
      instrumento_no_inscrito: !!d.instrumento_no_inscrito, descripcion_instrumento: d.descripcion_instrumento || "",
    };
    // Ayuda previa (el servidor también lo valida): HU-02, secuencia > 10.000.
    if (cuerpo.instrumento_no_inscrito && u.rol === "CORREDOR" && cuerpo.secuencia_evento <= 10000) {
      aviso("Para un instrumento no inscrito la secuencia de evento debe ser mayor que 10.000 (ERR_INVALID_SEQUENCE).");
      return;
    }
    if (cuerpo.modo === "MONTOS") cuerpo.montos = leerMontos(); else cuerpo.factores = leerFactores();
    if (c) cuerpo.version = c.version;
    try {
      const r = await api(c ? `calificaciones/${c.id}/` : "calificaciones/", { metodo: c ? "PUT" : "POST", cuerpo });
      aviso("Calificación guardada." + (r.avisos?.length ? " " + r.avisos.map((a) => a.mensaje).join(" ") : ""), "ok");
      conservarAviso = true;
      ir("#editar/" + r.id);
    } catch (e) { aviso(textoError(e)); }
  });

  // Eliminar con confirmación en dos pasos (HU-05), sin ventanas emergentes.
  const be = $("#btn-eliminar");
  if (be) be.addEventListener("click", async () => {
    if (!be.dataset.confirmar) {
      be.dataset.confirmar = "1";
      be.textContent = "¿Confirmar eliminación? Pulse otra vez";
      setTimeout(() => { delete be.dataset.confirmar; be.textContent = "Eliminar"; }, 5000);
      return;
    }
    try {
      await api(`calificaciones/${c.id}/`, { metodo: "DELETE" });
      aviso("Calificación eliminada. Si existía un dato de la Bolsa para ese evento, vuelve a mostrarse.", "ok");
      conservarAviso = true;
      ir("#catalogo");
    } catch (e) { aviso(textoError(e)); }
  });

  aplicarModo();

  if (c) {
    try {
      const h = await api(`calificaciones/${c.id}/historial/`);
      $("#historial").innerHTML = h.length === 0 ? "<p class='ayuda'>Sin versiones anteriores.</p>" : `
        <table><thead><tr><th>Versión</th><th>Operación</th><th>Vigente desde</th><th>Hasta</th><th>Cambiada por</th><th class="num">Factor 8</th></tr></thead><tbody>
        ${h.map((v) => `<tr><td>${esc(v.version)}</td><td>${esc(v.operacion)}</td><td>${esc(fechaLocal(v.vigente_desde))}</td>
          <td>${esc(fechaLocal(v.vigente_hasta))}</td><td>${esc(v.cambiado_por)}</td><td class="num">${esc(v.datos.factor_08)}</td></tr>`).join("")}
        </tbody></table>`;
    } catch (e) { $("#historial").textContent = textoError(e); }
  }
}

/* ---- Carga masiva (HU-06, HU-07, HU-08) ---- */
function pantallaCarga() {
  $("#contenido").innerHTML = `
    <div class="panel">
      <h1>Carga masiva</h1>
      <p class="ayuda">Archivo CSV UTF-8, separado por comas, con 38 columnas en el orden de la plantilla, máximo 10 MB.
        Las filas con errores se rechazan y las válidas se guardan. Una fila con la misma clave que un registro existente lo actualiza.</p>
      <div class="fila">
        <div class="campo"><label>Modalidad</label><select id="c-modalidad">
          <option value="FACTORES">Factores 8 a 37</option><option value="MONTOS">Montos (el sistema calcula los factores)</option></select></div>
        <button class="btn btn-sec" id="b-plantilla" type="button">Descargar plantilla</button>
      </div>
      <div class="zona-archivo" id="zona" style="margin-top:12px">
        Arrastre aquí su archivo .csv o <label style="color:var(--primario);cursor:pointer;text-decoration:underline">elíjalo
        <input type="file" id="c-archivo" accept=".csv,text/csv" class="oculto"></label>
        <div id="c-nombre" class="ayuda"></div>
      </div>
      <div class="fila" style="margin-top:12px"><button class="btn" id="b-previa" disabled>Ver vista previa</button></div>
    </div>
    <div id="c-resultado"></div>
    <div class="panel"><h2>Cargas anteriores</h2><div id="c-lotes" class="tabla-cont">Cargando…</div></div>`;

  let archivo = null;
  const elegir = (f) => {
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".csv")) { aviso("El archivo debe ser .csv"); return; }
    if (f.size > 10 * 1024 * 1024) { aviso("El archivo supera 10 MB (ERR_FILE_TOO_LARGE)."); return; }
    archivo = f; limpiarAviso();
    $("#c-nombre").textContent = `${f.name} (${(f.size / 1024).toFixed(1)} KB)`;
    $("#b-previa").disabled = false;
  };
  $("#c-archivo").addEventListener("change", (e) => elegir(e.target.files[0]));
  const zona = $("#zona");
  zona.addEventListener("dragover", (e) => { e.preventDefault(); zona.classList.add("encima"); });
  zona.addEventListener("dragleave", () => zona.classList.remove("encima"));
  zona.addEventListener("drop", (e) => { e.preventDefault(); zona.classList.remove("encima"); elegir(e.dataTransfer.files[0]); });
  $("#b-plantilla").addEventListener("click", () => {
    const m = $("#c-modalidad").value;
    descargar(`cargas/plantilla/?modalidad=${m}`, `plantilla_${m.toLowerCase()}.csv`);
  });

  $("#b-previa").addEventListener("click", async () => {
    const fd = new FormData();
    fd.append("archivo", archivo);
    fd.append("modalidad", $("#c-modalidad").value);
    $("#b-previa").disabled = true;
    try {
      const r = await api("cargas/", { metodo: "POST", formulario: fd });
      mostrarPrevia(r);
    } catch (e) { aviso(textoError(e)); }
    $("#b-previa").disabled = false;
  });
  listarLotes();
}

function tablaRechazos(rechazos) {
  if (!rechazos.length) return "<p class='ayuda'>Sin filas rechazadas.</p>";
  return `<table><thead><tr><th class="num">Fila</th><th>Código</th><th>Detalle</th></tr></thead><tbody>
    ${rechazos.map((r) => `<tr><td class="num">${esc(r.fila)}</td><td>${esc(r.codigo)}</td><td style="white-space:normal">${esc(r.detalle)}</td></tr>`).join("")}</tbody></table>`;
}

function mostrarPrevia(r) {
  $("#c-resultado").innerHTML = `
    <div class="panel">
      <h2>Vista previa del lote ${esc(r.id_lote)} — ${esc(r.nombre_archivo)}</h2>
      <div class="resumen">
        <div class="dato"><b>${r.total_filas}</b>filas</div><div class="dato"><b>${r.nuevos}</b>nuevas</div>
        <div class="dato"><b>${r.actualizados}</b>actualizan</div><div class="dato"><b>${r.rechazados}</b>rechazadas</div>
      </div>
      <p class="ayuda">Huella SHA-256 del archivo: ${esc(r.hash_archivo)}</p>
      <div class="tabla-cont"><table><thead><tr><th class="num">Fila</th><th>Acción</th><th>Ejercicio</th><th>Mercado</th><th>Instrumento</th>
        <th class="num">Secuencia</th><th>Fecha pago</th>${BASE.slice(0, 4).map((n) => `<th class="num">F${n}</th>`).join("")}<th>Avisos</th></tr></thead><tbody>
        ${r.vista_previa.map((f) => `<tr><td class="num">${f.fila}</td><td>${esc(f.accion)}</td><td>${esc(f.ejercicio)}</td><td>${esc(f.mercado)}</td>
          <td>${esc(f.instrumento)}${f.no_inscrito ? " (no inscrito)" : ""}</td><td class="num">${esc(f.secuencia_evento)}</td><td>${esc(f.fecha_pago)}</td>
          ${BASE.slice(0, 4).map((n) => `<td class="num">${esc(f.factores["factor_" + dos(n)])}</td>`).join("")}<td>${esc(f.avisos.join(", "))}</td></tr>`).join("")}
      </tbody></table></div>
      ${r.vista_previa.length < r.nuevos + r.actualizados ? `<p class="ayuda">Se muestran las primeras ${r.vista_previa.length} filas válidas.</p>` : ""}
      <h2 style="margin-top:14px">Filas rechazadas</h2><div class="tabla-cont">${tablaRechazos(r.rechazos)}</div>
      <div class="fila" style="margin-top:14px">
        <button class="btn" id="b-confirmar" ${r.nuevos + r.actualizados === 0 ? "disabled" : ""}>Confirmar carga (${r.nuevos + r.actualizados} filas)</button>
        <button class="btn btn-sec" id="b-descartar">Descartar</button>
      </div>
    </div>`;
  $("#b-confirmar").addEventListener("click", async () => {
    $("#b-confirmar").disabled = true;
    try {
      const f = await api(`cargas/${r.id_lote}/confirmar/`, { metodo: "POST" });
      aviso(`Carga confirmada: ${f.insertadas} nuevas, ${f.actualizadas} actualizadas, ${f.rechazadas} rechazadas.`, "ok");
      $("#c-resultado").innerHTML = `<div class="panel"><h2>Informe de errores del lote ${f.id_lote}</h2><div class="tabla-cont">${tablaRechazos(f.rechazos)}</div></div>`;
      listarLotes();
    } catch (e) { aviso(textoError(e)); }
  });
  $("#b-descartar").addEventListener("click", async () => {
    try { await api(`cargas/${r.id_lote}/descartar/`, { metodo: "POST" }); $("#c-resultado").innerHTML = ""; aviso("Lote descartado.", "info"); listarLotes(); }
    catch (e) { aviso(textoError(e)); }
  });
}

async function listarLotes() {
  try {
    const lotes = await api("cargas/");
    $("#c-lotes").innerHTML = lotes.length === 0 ? "<p class='ayuda'>Aún no hay cargas.</p>" : `
      <table><thead><tr><th class="num">Lote</th><th>Archivo</th><th>Modalidad</th><th>Estado</th><th>Usuario</th>
      <th class="num">Nuevas</th><th class="num">Actualizadas</th><th class="num">Rechazadas</th><th>Fecha</th></tr></thead><tbody>
      ${lotes.map((l) => `<tr class="clic" data-id="${l.id_lote}"><td class="num">${l.id_lote}</td><td>${esc(l.nombre_archivo)}</td><td>${esc(l.modalidad)}</td>
        <td>${esc(l.estado)}</td><td>${esc(l.usuario)}</td><td class="num">${l.insertadas}</td><td class="num">${l.actualizadas}</td>
        <td class="num">${l.rechazadas}</td><td>${esc(fechaLocal(l.creado_en))}</td></tr>`).join("")}</tbody></table>`;
    $("#c-lotes").querySelectorAll("tr.clic").forEach((tr) => tr.addEventListener("click", async () => {
      const l = await api(`cargas/${tr.dataset.id}/`);
      $("#c-resultado").innerHTML = `<div class="panel"><h2>Lote ${l.id_lote} — ${esc(l.nombre_archivo)} (${esc(l.estado)})</h2>
        <p>${l.insertadas} nuevas, ${l.actualizadas} actualizadas, ${l.rechazadas} rechazadas.</p>
        <div class="tabla-cont">${tablaRechazos(l.rechazos)}</div></div>`;
    }));
  } catch (e) { $("#c-lotes").textContent = textoError(e); }
}

/* ---- Bitácora de auditoría (HU-09) ---- */
let filtrosBitacora = { pagina: 1 };

function pantallaBitacora() {
  const u = Sesion.usuario;
  const f = filtrosBitacora;
  $("#contenido").innerHTML = `
    <div class="panel">
      <h1>Bitácora de auditoría</h1>
      <p class="ayuda">Solo lectura. Cada alta, modificación o baja queda registrada por la base de datos, encadenada con un hash SHA-256.
        ${u.rol === "AUDITOR" ? "Sus consultas quedan registradas y las ve el administrador NUAM." : ""}
        ${u.rol === "CORREDOR" ? "Ve los cambios de datos de la Bolsa y de su corredora." : ""}</p>
      <form id="f-bit" class="fila">
        <div class="campo"><label>Usuario</label><input name="usuario" value="${esc(f.usuario || "")}"></div>
        <div class="campo"><label>Instrumento</label><input name="instrumento" value="${esc(f.instrumento || "")}"></div>
        <div class="campo"><label>Desde</label><input type="date" name="fecha_desde" value="${esc(f.fecha_desde || "")}"></div>
        <div class="campo"><label>Hasta</label><input type="date" name="fecha_hasta" value="${esc(f.fecha_hasta || "")}"></div>
        <div class="campo"><label>Operación</label><select name="operacion"><option value="">Todas</option>
          ${["ALTA", "MODIFICACION", "BAJA"].map((o) => `<option ${f.operacion === o ? "selected" : ""}>${o}</option>`).join("")}</select></div>
        <button class="btn" type="submit">Buscar</button>
        <button class="btn btn-sec" type="button" id="b-exportar">Exportar CSV</button>
        ${u.rol !== "CORREDOR" ? `<button class="btn btn-sec" type="button" id="b-verificar">Verificar integridad</button>` : ""}
      </form>
    </div>
    <div class="panel"><div id="bit-grilla" class="tabla-cont">Cargando…</div><div id="bit-pag" class="paginacion"></div></div>
    <div id="bit-detalle"></div>`;
  const params = () => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(filtrosBitacora)) if (v && k !== "pagina") p.set(k, v);
    return p;
  };
  $("#f-bit").addEventListener("submit", (ev) => {
    ev.preventDefault();
    filtrosBitacora = Object.fromEntries(new FormData(ev.target).entries());
    filtrosBitacora.pagina = 1;
    cargarBitacora(params);
  });
  $("#b-exportar").addEventListener("click", () => { const p = params(); p.set("formato", "csv"); descargar("auditoria/eventos/?" + p, "bitacora_auditoria.csv"); });
  const bv = $("#b-verificar");
  if (bv) bv.addEventListener("click", async () => {
    try {
      const r = await api("auditoria/verificar/");
      aviso(r.integra ? `Cadena íntegra: ${r.eventos_revisados} eventos revisados.` :
        `Se detectaron ${r.problemas.length} problema(s): ` + r.problemas.slice(0, 5).map((p) => `evento ${p.id_evento}: ${p.problema}`).join(" | "),
        r.integra ? "ok" : "error");
    } catch (e) { aviso(textoError(e)); }
  });
  cargarBitacora(params);
}

async function cargarBitacora(params) {
  const p = params();
  p.set("page", filtrosBitacora.pagina || 1);
  try {
    const d = await api("auditoria/eventos/?" + p);
    $("#bit-grilla").innerHTML = d.count === 0 ? "<p>Sin eventos.</p>" : `
      <table><thead><tr><th class="num">N°</th><th>Fecha (local)</th><th>Usuario</th><th>Rol</th><th>Método</th><th class="num">Lote</th>
      <th>Tabla</th><th>Operación</th><th>Clave del registro</th></tr></thead><tbody>
      ${d.results.map((e) => `<tr class="clic" data-id="${e.id_evento}"><td class="num">${e.id_evento}</td><td>${esc(fechaLocal(e.ocurrido_en))}</td>
        <td>${esc(e.usuario)}</td><td>${esc(e.rol)}</td><td>${esc(e.metodo)}</td><td class="num">${esc(e.id_lote ?? "")}</td>
        <td>${esc(e.tabla)}</td><td>${esc(e.operacion)}</td><td>${esc(e.clave_registro)}</td></tr>`).join("")}</tbody></table>`;
    $("#bit-grilla").querySelectorAll("tr.clic").forEach((tr) => tr.addEventListener("click", () => {
      const e = d.results.find((x) => String(x.id_evento) === tr.dataset.id);
      mostrarEvento(e);
    }));
    const pag = filtrosBitacora.pagina || 1;
    $("#bit-pag").innerHTML = `<span>${d.count} evento(s)</span>
      <button class="btn btn-sec btn-chico" ${d.previous ? "" : "disabled"} id="bp-ant">Anterior</button><span>Página ${pag}</span>
      <button class="btn btn-sec btn-chico" ${d.next ? "" : "disabled"} id="bp-sig">Siguiente</button>`;
    $("#bp-ant").onclick = () => { filtrosBitacora.pagina = pag - 1; cargarBitacora(params); };
    $("#bp-sig").onclick = () => { filtrosBitacora.pagina = pag + 1; cargarBitacora(params); };
  } catch (e) { $("#bit-grilla").innerHTML = ""; aviso(textoError(e)); }
}

function mostrarEvento(e) {
  const antes = e.valores_antes ? JSON.parse(e.valores_antes) : {};
  const despues = e.valores_despues ? JSON.parse(e.valores_despues) : {};
  let campos = [...new Set([...Object.keys(antes), ...Object.keys(despues)])].sort();
  // En una modificación se muestran solo los campos que cambiaron.
  if (e.operacion === "MODIFICACION") campos = campos.filter((k) => JSON.stringify(antes[k]) !== JSON.stringify(despues[k]));
  $("#bit-detalle").innerHTML = `<div class="panel"><h2>Evento ${e.id_evento}: ${esc(e.operacion)} en ${esc(e.tabla)}</h2>
    <p class="ayuda">Hash: ${esc(e.hash_evento)}<br>Hash anterior: ${esc(e.hash_anterior)}</p>
    <div class="tabla-cont"><table><thead><tr><th>Campo</th><th>Antes</th><th>Después</th></tr></thead><tbody>
    ${campos.map((k) => `<tr class="${JSON.stringify(antes[k]) !== JSON.stringify(despues[k]) ? "diff-cambio" : ""}"><td>${esc(k)}</td>
      <td>${esc(antes[k] ?? "")}</td><td>${esc(despues[k] ?? "")}</td></tr>`).join("")}</tbody></table></div></div>`;
  $("#bit-detalle").scrollIntoView({ behavior: "smooth" });
}

/* ---- Consultas del auditor (solo administrador NUAM, "testigo") ---- */
async function pantallaConsultas() {
  $("#contenido").innerHTML = `<div class="panel"><h1>Consultas del auditor</h1>
    <p class="ayuda">Cada vez que un auditor consulta la bitácora queda registrado aquí.</p><div id="cons" class="tabla-cont">Cargando…</div></div>`;
  try {
    const d = await api("auditoria/consultas/");
    $("#cons").innerHTML = d.count === 0 ? "<p>Sin consultas registradas.</p>" : `<table><thead><tr><th class="num">N°</th><th>Fecha</th><th>Usuario</th>
      <th>Filtros</th><th class="num">Resultados</th><th>IP</th></tr></thead><tbody>
      ${d.results.map((c) => `<tr><td class="num">${c.id_consulta}</td><td>${esc(fechaLocal(c.consultado_en))}</td><td>${esc(c.usuario)}</td>
        <td>${esc(c.filtros)}</td><td class="num">${c.resultados}</td><td>${esc(c.ip)}</td></tr>`).join("")}</tbody></table>`;
  } catch (e) { $("#cons").textContent = textoError(e); }
}
