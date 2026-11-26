const $ = (id) => document.getElementById(id);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let catalogo = [];
let usuariosCache = [];
let sesion = null;                       // datos de la sesión: { correo, rol, nombre, nua }
const esAdmin = () => !!sesion && sesion.rol === "admin";

/* ---------- comunicación con el Back-End ---------- */
async function api(url, metodo = "GET", cuerpo = null) {
  const opciones = { method: metodo, headers: { "Content-Type": "application/json" } };
  if (cuerpo) opciones.body = JSON.stringify(cuerpo);
  const resp = await fetch(url, opciones);
  let json;
  try { json = await resp.json(); }
  catch { json = { ok: false, mensaje: "Respuesta inesperada del servidor.", traza: [], datos: null }; }
  if (resp.status === 401 && url !== "/api/login") mostrarLogin("Tu sesión terminó. Inicia sesión de nuevo.");
  return json;
}

/* ---------- mensajes y traza ---------- */
let temporizador;
function mostrarMensaje(ok, texto) {
  const m = $("mensaje");
  m.className = "mensaje " + (ok ? "ok" : "error");
  m.textContent = (ok ? "✔ " : "✖ ") + texto;
  clearTimeout(temporizador);
  temporizador = setTimeout(() => m.classList.add("oculto"), 7000);
}

function mostrarTraza(pasos) {
  const lista = $("traza");
  if (!lista) return; 
  lista.innerHTML = "";
  (pasos || []).forEach((p) => {
    const li = document.createElement("li");
    li.textContent = p;
    li.className = p.startsWith("Back-End") ? "back" : p.startsWith("Front-End") ? "front" : "usuario";
    lista.appendChild(li);
  });
}

function resultado(r) {
  mostrarMensaje(r.ok, r.mensaje);
  mostrarTraza(r.traza);
}

function errorDialogo(id, texto) {
  const e = $(id);
  e.textContent = "✖ " + texto;
  e.classList.remove("oculto");
}

/* ---------- inicio y cierre de sesión ---------- */
function mostrarLogin(aviso) {
  sesion = null;
  document.body.className = "sin-sesion";
  document.querySelectorAll("tbody").forEach((t) => (t.innerHTML = ""));
  ["tarjetas", "resultado-rec"].forEach((i) => ($(i).innerHTML = ""));
  usuariosCache = [];
  $("l-pass").value = "";
  if (aviso) errorLogin(aviso); else $("login-error").classList.add("oculto");
}

function errorLogin(texto) {
  $("login-error").textContent = "✖ " + texto;
  $("login-error").classList.remove("oculto");
}

function entrar(s) {
  sesion = s;
  document.body.className = "rol-" + s.rol;
  $("sesion-nombre").textContent = s.nombre || s.correo;
  $("sesion-rol").textContent = esAdmin() ? "Administrador" : "Usuario";
  $("prestamos-titulo").textContent = esAdmin() ? "Préstamos y devoluciones" : "Mis préstamos";
  $("prestamos-form-titulo").textContent = esAdmin() ? "Registrar préstamo" : "Pedir un libro";
  $("btn-prestar").textContent = esAdmin() ? "Registrar préstamo" : "Pedir libro";
  $("reservas-titulo").textContent = esAdmin() ? "Reservas" : "Mis reservas";
  $("rec-titulo").textContent = esAdmin() ? "Recomendaciones de lectura" : "Recomendaciones para ti";
  $("inicio-sub").textContent = esAdmin() ? "Resumen general de la biblioteca (datos calculados por el Back-End)." : "Tu resumen personal y la disponibilidad del catálogo.";
  refrescarCatalogoBase();
  document.querySelector('.nav-btn[data-seccion="inicio"]').click();
}

async function hacerLogin() {
  const r = await api("/api/login", "POST", { correo: $("l-correo").value, password: $("l-pass").value });
  $("l-pass").value = "";
  if (!r.ok) { errorLogin(r.mensaje); mostrarTraza(r.traza); return; }
  $("login-error").classList.add("oculto");
  entrar(r.datos);
  resultado(r);
}
$("btn-login").addEventListener("click", hacerLogin);
$("l-pass").addEventListener("keydown", (e) => e.key === "Enter" && hacerLogin());
$("l-correo").addEventListener("keydown", (e) => e.key === "Enter" && $("l-pass").focus());
$("btn-salir").addEventListener("click", async () => {
  const r = await api("/api/logout", "POST");
  mostrarLogin();
  mostrarTraza(r.traza);
});

/* ---------- navegación ---------- */
document.querySelectorAll(".nav-btn").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll(".nav-btn").forEach((x) => x.classList.remove("activo"));
    document.querySelectorAll(".seccion").forEach((s) => s.classList.remove("visible"));
    b.classList.add("activo");
    $(b.dataset.seccion).classList.add("visible");
    $("mensaje").classList.add("oculto");
    cargarSeccion(b.dataset.seccion);
  })
);

function cargarSeccion(s) {
  if (s === "inicio") cargarResumen();
  if (s === "catalogo") buscarLibros();
  if (s === "usuarios" && esAdmin()) cargarUsuarios();
  if (s === "prestamos") cargarPrestamos();
  if (s === "reservas") cargarReservas();
  if (s === "recomendaciones" && !esAdmin()) cargarRecomendaciones(sesion.nua);
}

/* ---------- INICIO ---------- */
async function cargarResumen() {
  const r = await api("/api/resumen");
  if (!r.ok) return;
  const d = r.datos;
  $("tarjetas").innerHTML = d.rol === "admin" ? `
    <div class="tarjeta"><b>${d.titulos}</b><span>Títulos en catálogo</span></div>
    <div class="tarjeta"><b>${d.ejemplares_disponibles}</b><span>Ejemplares disponibles</span></div>
    <div class="tarjeta"><b>${d.usuarios}</b><span>Usuarios registrados</span></div>
    <div class="tarjeta dorado"><b>${d.prestamos_activos}</b><span>Préstamos activos</span></div>
    <div class="tarjeta rojo"><b>${d.prestamos_vencidos}</b><span>Préstamos vencidos</span></div>
    <div class="tarjeta"><b>${d.reservas_activas}</b><span>Reservas activas</span></div>` : `
    <div class="tarjeta"><b>${d.titulos}</b><span>Títulos en catálogo</span></div>
    <div class="tarjeta"><b>${d.ejemplares_disponibles}</b><span>Ejemplares disponibles</span></div>
    <div class="tarjeta dorado"><b>${d.mis_prestamos_activos}</b><span>Mis préstamos activos</span></div>
    <div class="tarjeta rojo"><b>${d.mis_prestamos_vencidos}</b><span>Mis préstamos vencidos</span></div>
    <div class="tarjeta"><b>${d.mis_reservas_activas}</b><span>Mis reservas activas</span></div>
    <div class="tarjeta ${d.mi_multa > 0 ? "rojo" : ""}"><b>$${d.mi_multa}</b><span>Multa pendiente</span></div>`;
}

/* ---------- CATÁLOGO ---------- */
function accionesLibro(l) {
  if (esAdmin()) {
    return `<button class="btn chico" onclick="abrirLibro(${l.id})">Editar</button><button class="btn chico peligro" onclick="quitarLibro(${l.id})">Quitar</button>`;
  }
  return l.disponibles > 0
    ? `<button class="btn chico" onclick="pedirLibro(${l.id})">Pedir</button>`
    : `<button class="btn chico sec" onclick="reservarLibro(${l.id})">Reservar</button>`;
}

async function buscarLibros() {
  const q = encodeURIComponent($("busqueda").value);
  const c = encodeURIComponent($("filtro-categoria").value);
  const r = await api(`/api/libros?q=${q}&categoria=${c}`);
  if (!r.ok) return;
  mostrarTraza(r.traza);
  $("tabla-libros").innerHTML = r.datos.length
    ? r.datos.map((l) => `<tr><td>${l.id}</td><td>${esc(l.titulo)}</td><td>${esc(l.autor)}</td><td>${esc(l.categoria)}</td><td>${l.anio}</td>
        <td><span class="etiqueta ${l.disponibles > 0 ? "e-ok" : "e-err"}">${l.disponibles} de ${l.total}</span></td>
        <td>${accionesLibro(l)}</td></tr>`).join("")
    : `<tr><td colspan="7">No se encontraron libros con esa búsqueda.</td></tr>`;
}
$("btn-buscar").addEventListener("click", buscarLibros);
$("busqueda").addEventListener("keydown", (e) => e.key === "Enter" && buscarLibros());
$("btn-limpiar").addEventListener("click", () => { $("busqueda").value = ""; $("filtro-categoria").value = ""; buscarLibros(); });

async function pedirLibro(id) {
  resultado(await api("/api/prestamos", "POST", { libro_id: id, fecha_limite: vencimientoPorDefecto() }));
  buscarLibros();
}
async function reservarLibro(id) {
  resultado(await api("/api/reservas", "POST", { libro_id: id }));
}

/* --- administrador: agregar / editar / quitar libros --- */
let libroEditando = null;
function abrirLibro(id = null) {
  libroEditando = id;
  const l = id ? catalogo.find((x) => x.id === id) : null;
  $("dlg-libro-titulo").textContent = l ? "Editar libro" : "Agregar libro";
  $("b-titulo").value = l ? l.titulo : "";
  $("b-autor").value = l ? l.autor : "";
  $("b-categoria").value = l ? l.categoria : "";
  $("b-anio").value = l ? l.anio : "";
  $("b-total").value = l ? l.total : 1;
  $("dlg-libro-nota").textContent = l
    ? `Hay ${l.total - l.disponibles} ejemplar(es) prestado(s); el total no puede ser menor a esa cantidad.`
    : "Los ejemplares nuevos quedan disponibles de inmediato.";
  $("dlg-libro-error").classList.add("oculto");
  $("dlg-libro").showModal();
}
$("btn-agregar-libro").addEventListener("click", () => abrirLibro());
$("dlg-libro-cancelar").addEventListener("click", () => $("dlg-libro").close());
$("dlg-libro-guardar").addEventListener("click", async () => {
  const cuerpo = { titulo: $("b-titulo").value, autor: $("b-autor").value, categoria: $("b-categoria").value, anio: $("b-anio").value, total: $("b-total").value };
  const r = libroEditando ? await api(`/api/libros/${libroEditando}`, "PUT", cuerpo) : await api("/api/libros", "POST", cuerpo);
  if (!r.ok) { errorDialogo("dlg-libro-error", r.mensaje); mostrarTraza(r.traza); return; }
  $("dlg-libro").close();
  resultado(r);
  await refrescarCatalogoBase();
  buscarLibros();
});
async function quitarLibro(id) {
  const l = catalogo.find((x) => x.id === id);
  if (!confirm(`¿Quitar «${l ? l.titulo : id}» del catálogo?`)) return;
  resultado(await api(`/api/libros/${id}`, "DELETE"));
  await refrescarCatalogoBase();
  buscarLibros();
}

/* ---------- USUARIOS (administrador) ---------- */
const etiquetaRol = (rol) => rol === "admin" ? `<span class="etiqueta e-warn">Administrador</span>`
  : rol === "usuario" ? `<span class="etiqueta e-ok">Usuario</span>` : `<span class="etiqueta e-gris">Sin acceso</span>`;

async function cargarUsuarios() {
  const r = await api("/api/usuarios");
  if (!r.ok) return;
  usuariosCache = r.datos;
  $("tabla-usuarios").innerHTML = r.datos.map((u) => `<tr><td>${esc(u.nua)}</td><td>${esc(u.nombre)}</td><td>${esc(u.correo)}</td><td>${esc(u.tipo)}</td>
    <td>${etiquetaRol(u.rol)}</td>
    <td>${u.prestamos_activos}</td>
    <td>${u.multa > 0 ? `<span class="etiqueta e-err">$${u.multa}</span>` : `<span class="etiqueta e-ok">Sin multa</span>`}</td>
    <td><button class="btn chico sec" onclick="abrirAcceso('${esc(u.nua)}')">Editar acceso</button>
        ${u.multa > 0 ? `<button class="btn chico" onclick="pagarMulta('${esc(u.nua)}')">Pagar multa</button>` : ""}</td></tr>`).join("");
}
$("btn-registrar-usuario").addEventListener("click", async () => {
  const r = await api("/api/usuarios", "POST", {
    nua: $("u-nua").value, nombre: $("u-nombre").value, correo: $("u-correo").value, tipo: $("u-tipo").value,
    rol: $("u-rol").value, password: $("u-pass").value });
  resultado(r);
  if (r.ok) { ["u-nua", "u-nombre", "u-correo", "u-pass"].forEach((i) => ($(i).value = "")); cargarUsuarios(); }
});
async function pagarMulta(nua) { resultado(await api(`/api/usuarios/${nua}/pagar`, "POST")); cargarUsuarios(); }

let accesoNua = null;
function abrirAcceso(nua) {
  const u = usuariosCache.find((x) => x.nua === nua);
  if (!u) return;
  accesoNua = nua;
  $("acc-nombre").textContent = u.nombre;
  $("acc-rol").value = u.rol || "usuario";
  $("acc-pass").value = "";
  $("acc-pass").placeholder = u.rol ? "Vacía = conservar la actual" : "Mínimo 6 caracteres";
  $("acc-nota").textContent = u.rol
    ? `Inicia sesión con ${u.correo_acceso}. Escribe una contraseña solo si quieres restablecerla.`
    : `Este usuario todavía no puede iniciar sesión. Entrará con ${u.correo}; asígnale un rol y una contraseña inicial.`;
  $("acc-error").classList.add("oculto");
  $("dlg-acceso").showModal();
}
$("acc-cancelar").addEventListener("click", () => $("dlg-acceso").close());
$("acc-guardar").addEventListener("click", async () => {
  const r = await api(`/api/usuarios/${accesoNua}/acceso`, "PUT", { rol: $("acc-rol").value, password: $("acc-pass").value });
  if (!r.ok) { errorDialogo("acc-error", r.mensaje); mostrarTraza(r.traza); return; }
  $("dlg-acceso").close();
  resultado(r);
  cargarUsuarios();
});

/* ---------- PRÉSTAMOS ---------- */
async function cargarPrestamos() {
  const r = await api("/api/prestamos");
  if (!r.ok) return;
  const clase = { Activo: "e-ok", Vencido: "e-err", Devuelto: "e-gris" };
  $("tabla-prestamos").innerHTML = r.datos.length ? r.datos.map((p) => `<tr><td>${p.id}</td>
    <td class="solo-admin">${esc(p.usuario)}<br><small>${esc(p.nua)}</small></td><td>${esc(p.libro)}</td>
    <td>${p.fecha_prestamo}</td><td>${p.fecha_limite}</td><td>${p.fecha_devolucion}</td>
    <td><span class="etiqueta ${clase[p.estado]}">${p.estado}${p.dias_retraso ? ` (${p.dias_retraso} d)` : ""}</span></td>
    <td>${p.multa ? "$" + p.multa : "—"}</td>
    <td class="solo-admin">${p.estado !== "Devuelto" ? `<button class="btn chico" onclick="devolver(${p.id})">Devolver</button>` : ""}</td></tr>`).join("")
    : `<tr><td colspan="9">Todavía no hay préstamos registrados.</td></tr>`;
}
function vencimientoPorDefecto() {
  const d = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}
$("btn-prestar").addEventListener("click", async () => {
  const r = await api("/api/prestamos", "POST", { nua: $("p-nua").value, libro_id: $("p-libro").value, fecha_limite: $("p-vence").value });
  resultado(r);
  if (r.ok) { $("p-nua").value = ""; $("p-vence").value = vencimientoPorDefecto(); cargarPrestamos(); }
});
async function devolver(id) { resultado(await api("/api/devoluciones", "POST", { prestamo_id: id })); cargarPrestamos(); }

/* ---------- RESERVAS ---------- */
async function cargarReservas() {
  const r = await api("/api/reservas");
  if (!r.ok) return;
  $("tabla-reservas").innerHTML = r.datos.length
    ? r.datos.map((x) => `<tr><td>${x.id}</td><td class="solo-admin">${esc(x.usuario)}</td><td>${esc(x.libro)}</td><td>${x.fecha}</td>
        <td><span class="etiqueta ${x.estado === "Activa" ? "e-warn" : "e-ok"}">${x.estado}</span></td></tr>`).join("")
    : `<tr><td colspan="5">Todavía no hay reservas registradas.</td></tr>`;
}
$("btn-reservar").addEventListener("click", async () => {
  const r = await api("/api/reservas", "POST", { nua: $("r-nua").value, libro_id: $("r-libro").value });
  resultado(r);
  if (r.ok) { $("r-nua").value = ""; cargarReservas(); }
});

/* ---------- RECOMENDACIONES ---------- */
async function cargarRecomendaciones(nua) {
  const r = await api(`/api/recomendaciones/${encodeURIComponent((nua || "").trim() || "-")}`);
  resultado(r);
  $("resultado-rec").innerHTML = r.ok
    ? `<div class="caja"><b>${esc(r.datos.motivo)}</b></div><div class="rec">` +
      r.datos.libros.map((l) => `<div class="libro"><b>${esc(l.titulo)}</b><span>${esc(l.autor)}</span><span>${esc(l.categoria)} · ${l.disponibles} disponible(s)</span></div>`).join("") + "</div>"
    : "";
}
$("btn-recomendar").addEventListener("click", () => cargarRecomendaciones($("rec-nua").value));

/* ---------- datos base del catálogo (filtros y listas desplegables) ---------- */
async function refrescarCatalogoBase() {
  const r = await api("/api/libros");
  if (!r.ok) return;
  catalogo = r.datos;
  const categorias = [...new Set(catalogo.map((l) => l.categoria))].sort();
  const filtro = $("filtro-categoria").value;
  $("filtro-categoria").innerHTML = `<option value="">Todas las categorías</option>` + categorias.map((c) => `<option>${esc(c)}</option>`).join("");
  $("filtro-categoria").value = categorias.includes(filtro) ? filtro : "";
  $("lista-categorias").innerHTML = categorias.map((c) => `<option value="${esc(c)}">`).join("");
  const opciones = `<option value="">— Selecciona un libro —</option>` + catalogo.map((l) => `<option value="${l.id}">${esc(l.titulo)}</option>`).join("");
  $("p-libro").innerHTML = opciones;
  $("r-libro").innerHTML = opciones;
  $("p-vence").value = vencimientoPorDefecto();
}

/* ---------- arranque ---------- */
async function iniciar() {
  const r = await api("/api/sesion");
  if (r.ok && r.datos.autenticado) entrar(r.datos); else mostrarLogin();
}
iniciar();
