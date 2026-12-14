const loginView = document.querySelector("#login-view");
const appView = document.querySelector("#app-view");
const tokenKey = "seccrm_access_token";
let token = sessionStorage.getItem(tokenKey);
let customers = [];
let profile;
const roles = {viewer: "Lecteur", analyst: "Analyste", admin: "Administrateur"};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

async function request(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && !["/api/auth/login", "/api/auth/oidc"].includes(path)) logout();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "Une erreur est survenue.");
  return data;
}

function showToast(message) {
  const toast = document.querySelector("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  setTimeout(() => toast.classList.remove("visible"), 2600);
}

function riskClass(score) {
  return score >= 70 ? "risk-high" : score >= 40 ? "risk-medium" : "risk-low";
}

let poll;
async function refresh() {
  clearTimeout(poll);
  const [dashboard, customerRows, alerts] = await Promise.all([
    request("/api/dashboard"), request("/api/customers"), request("/api/alerts"),
  ]);
  customers = customerRows;
  if (dashboard.customer_risks.some(r => r.pending) || alerts.some(a => a.pending)) {
    poll = setTimeout(() => refresh().catch(e => showToast(e.message)), 4000);
  }
  document.querySelector("#stats").innerHTML = [
    ["Clients suivis", dashboard.customers, "Organisations dans le portefeuille"],
    ["Assets recensés", dashboard.assets, "Domaines, serveurs et applications"],
    ["Alertes ouvertes", dashboard.open_alerts, "Événements à qualifier ou traiter"],
  ].map(([label, value, note]) => `<article class="stat-card"><div class="stat-label">${label}</div><div class="stat-value">${value}</div><div class="stat-note">${note}</div></article>`).join("");

  const risks = new Map(dashboard.customer_risks.map((item) => [item.customer_id, item]));
  document.querySelector("#customers").innerHTML = customers.length
    ? customers.map((customer) => {
      const risk = risks.get(customer.id);
      return `<article class="customer-card"><div><div class="customer-name">${escapeHtml(customer.name)}</div><div class="customer-email">${escapeHtml(customer.contact_email || "Aucun email de contact")}</div></div><span class="risk-chip ${risk?.pending ? "risk-medium" : riskClass(risk?.risk_score || 0)}">${risk?.pending ? "Calcul en cours" : "Risque " + (risk?.risk_score || 0) + "/100"}</span></article>`;
    }).join("")
    : '<div class="empty-state">Ajoutez votre premier client pour commencer.</div>';

  for (const select of [document.querySelector("#alert-customer"), document.querySelector("#asset-customer")]) {
    const previous = select.value;
    select.innerHTML = customers.map((customer) => `<option value="${customer.id}">${escapeHtml(customer.name)}</option>`).join("");
    if (customers.some((customer) => String(customer.id) === previous)) select.value = previous;
  }
  await Promise.all([refreshAssets(), refreshCustomerAssets()]);

  document.querySelector("#alerts").innerHTML = alerts.length
    ? alerts.map((alert) => `<article class="alert-card">
      <div class="alert-head"><div class="alert-title">${escapeHtml(alert.title)}</div><span class="severity-chip severity-${alert.severity}">${escapeHtml(alert.severity)}</span></div>
      <div class="alert-meta">${escapeHtml(customers.find((c) => c.id === alert.customer_id)?.name || "Client")} · ${escapeHtml(alert.source)} · ${alert.pending ? "Calcul en attente" : "Score " + alert.risk_score + "/100"} · ${escapeHtml(alert.status)}</div>
      <div class="alert-recommendation">${escapeHtml(alert.recommendation)}</div>
      ${alert.enrichment.ips.length || alert.enrichment.domains.length ? `<div class="alert-meta">Indicateurs extraits : ${escapeHtml([...alert.enrichment.ips, ...alert.enrichment.domains].join(", "))}</div>` : ""}
      ${profile.role !== "viewer" && alert.status !== "resolved" ? `<button class="button button-quiet resolve-button" data-id="${alert.id}">Marquer résolue</button>` : ""}
    </article>`).join("")
    : '<div class="empty-state">Aucune alerte. Les nouvelles alertes apparaîtront ici.</div>';
}

async function refreshCustomerAssets() {
  const grouped = await Promise.all(customers.map(async (customer) => ({
    customer,
    assets: await request(`/api/customers/${customer.id}/assets`),
  })));
  const assets = grouped.flatMap(({ customer, assets: rows }) => rows.map((asset) => ({ customer, asset })));
  document.querySelector("#assets").innerHTML = assets.length
    ? assets.map(({ customer, asset }) => `<div class="asset-row"><div><div class="customer-name">${escapeHtml(asset.name)}</div><div class="customer-email">${escapeHtml(customer.name)} · ${escapeHtml(asset.identifier)}</div></div><span class="small-muted">${escapeHtml(asset.kind)} · criticité ${asset.criticality}/5</span></div>`).join("")
    : '<div class="empty-state">Aucun asset recensé pour le moment.</div>';
}

async function refreshAssets() {
  const customerId = document.querySelector("#alert-customer").value;
  const select = document.querySelector("#alert-asset");
  const previous = select.value;
  select.innerHTML = '<option value="">Aucun asset associé</option>';
  if (!customerId) return;
  const assets = await request(`/api/customers/${customerId}/assets`);
  select.innerHTML += assets.map((asset) => `<option value="${asset.id}">${escapeHtml(asset.name)} · ${escapeHtml(asset.identifier)}</option>`).join("");
  if (assets.some(a => String(a.id) === previous)) select.value = previous;
}

async function showApp() {
  profile = await request("/api/auth/me");
  document.querySelector("#session-label").textContent = [profile.username, roles[profile.role], profile.organization].join(" · ");
  for (const form of document.querySelectorAll("#customer-form,#asset-form,#alert-form")) {
    form.classList.toggle("hidden", profile.role === "viewer");
  }
  if (profile.role === "admin") {
    document.querySelector("#team").classList.remove("hidden");
    await loadTeam();
  }
  loginView.classList.add("hidden");
  appView.classList.remove("hidden");
  document.querySelector("#logout").classList.remove("hidden");
  refresh().catch((error) => showToast(error.message));
}

function logout() {
  token = null;
  sessionStorage.removeItem(tokenKey);
  window.location.reload();
  loginView.classList.remove("hidden");
  appView.classList.add("hidden");
  document.querySelector("#logout").classList.add("hidden");
}

document.querySelector("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const error = document.querySelector("#login-error");
  error.textContent = "";
  try {
    const result = await request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
    });
    token = result.access_token;
    sessionStorage.setItem(tokenKey, token);
    await showApp();
  } catch (reason) { error.textContent = reason.message; }
});

document.querySelector("#customer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  try {
    await request("/api/customers", { method: "POST", body: JSON.stringify(data) });
    event.target.reset();
    await refresh();
    showToast("Client ajouté.");
  } catch (error) { showToast(error.message); }
});

document.querySelector("#asset-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  const customerId = Number(data.customer_id);
  data.criticality = Number(data.criticality);
  delete data.customer_id;
  try {
    await request(`/api/customers/${customerId}/assets`, { method: "POST", body: JSON.stringify(data) });
    event.target.reset();
    await refresh();
    showToast("Asset ajouté.");
  } catch (error) { showToast(error.message); }
});

document.querySelector("#alert-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  data.customer_id = Number(data.customer_id);
  data.asset_id = data.asset_id ? Number(data.asset_id) : null;
  try {
    await request("/api/alerts", { method: "POST", body: JSON.stringify(data) });
    event.target.reset();
    document.querySelector("#alert-customer").value = String(customers[0]?.id || "");
    await refresh();
    showToast("Alerte enregistrée.");
  } catch (error) { showToast(error.message); }
});

document.querySelector("#alert-customer").addEventListener("change", () => refreshAssets().catch((error) => showToast(error.message)));
document.querySelector("#alerts").addEventListener("click", async (event) => {
  const button = event.target.closest(".resolve-button");
  if (!button) return;
  try {
    await request(`/api/alerts/${button.dataset.id}`, { method: "PATCH", body: JSON.stringify({ status: "resolved" }) });
    await refresh();
    showToast("Alerte résolue.");
  } catch (error) { showToast(error.message); }
});
async function loadTeam() {
  const users = await request("/api/users");
  document.querySelector("#members").innerHTML = users.map(u => `<article class="customer-card" data-id="${u.id}">
    <strong>${escapeHtml(u.username)} · ${roles[u.role]} · ${u.is_active ? "Actif" : "Suspendu"}</strong>
    ${u.role === "admin" ? "" : `
      <button class="button button-quiet" data-action="role" data-role="${u.role}">Passer en ${u.role === "viewer" ? "analyste" : "lecteur"}</button>
      <button class="button button-quiet" data-action="active" data-active="${u.is_active}">${u.is_active ? "Suspendre" : "Réactiver"}</button>
      <button class="button button-quiet" data-action="revoke">Révoquer les sessions</button>
      <input type="password" autocomplete="new-password" placeholder="Nouveau mot de passe" maxlength="256">
      <button class="button button-quiet" data-action="reset">Réinitialiser</button>`}
  </article>`).join("");
}

document.querySelector("#members").addEventListener("click", async event => {
  const button = event.target.closest("button");
  if (!button) return;
  const row = button.closest("article");
  const changes = {
    active: {is_active: button.dataset.active !== "true"},
    role: {role: button.dataset.role === "viewer" ? "analyst" : "viewer"},
    reset: {password: row.querySelector("input").value},
    revoke: {revoke: true}
  }[button.dataset.action];
  if (changes.password?.length < 12) return showToast("12 caractères minimum.");
  if (!confirm("Modifier ce compte et fermer ses sessions ?")) return;
  try {
    await request(`/api/users/${row.dataset.id}`, {method:"PATCH", body:JSON.stringify(changes)});
    await loadTeam();
    showToast("Compte mis à jour.");
  } catch (error) { showToast(error.message); }
});

for (const [selector, path] of [["#team-form","/api/users"],["#password-form","/api/auth/password"]]) {
  document.querySelector(selector).addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await request(path, {method:"POST", body:JSON.stringify(Object.fromEntries(new FormData(form)))});
      form.reset();
      if (path === "/api/auth/password") return logout();
      await loadTeam();
      showToast("Compte créé.");
    } catch (error) { showToast(error.message); }
  });
}

document.querySelector("#logout").addEventListener("click", async () => {
  try {
    await request("/api/auth/logout", {method:"POST"});
    logout();
  } catch (error) { showToast("Échec de la révocation. Réessayez."); }
});
function base64url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

async function initialize() {
  const params = new URLSearchParams(location.search);
  const callback = params.has("code") || params.has("error");
  if (callback) history.replaceState(null, "", "/");
  const config = await request("/api/auth/config");
  if (!config.local) {
    document.querySelectorAll("#login-form label,#login-form button[type=submit],#password-form").forEach(el => el.classList.add("hidden"));
  }
  if (config.authorization) {
    const button = document.querySelector("#sso");
    button.classList.remove("hidden");
    button.onclick = async () => {
      const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)));
      const state = random(), verifier = random(), nonce = random();
      const challenge = base64url(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
      sessionStorage.setItem("oidc", JSON.stringify({state, verifier, nonce}));
      const query = new URLSearchParams({client_id:config.client, redirect_uri:config.redirect, response_type:"code",
        scope:"openid", state, nonce, code_challenge:challenge, code_challenge_method:"S256", prompt:"login"});
      location.assign(config.authorization + "?" + query);
    };
  }
  if (callback) {
    const flow = JSON.parse(sessionStorage.getItem("oidc") || "null");
    sessionStorage.removeItem("oidc");
    if (!flow || flow.state !== params.get("state") || !params.get("code")) throw new Error("Connexion annulée ou expirée.");
    const result = await request("/api/auth/oidc", {method:"POST",
      body:JSON.stringify({code:params.get("code"), nonce:flow.nonce, verifier:flow.verifier})});
    token = result.access_token;
    sessionStorage.setItem(tokenKey, token);
  }
  if (token) await showApp();
}

initialize().catch(error => { document.querySelector("#login-error").textContent = error.message; });

document.querySelector("#audit").addEventListener("toggle", async event => {
  if (!event.target.open) return;
  const list = document.querySelector("#events");
  try {
    const rows = await request("/api/audit");
    list.innerHTML = rows.map(row => `<div class="asset-row">
      <span>${new Date(row.created_at).toLocaleString("fr-FR")}</span>
      <span>${escapeHtml(row.actor)}</span>
      <span>${escapeHtml(row.action)} · #${row.target_id}</span></div>`).join("") || "Aucune action enregistrée.";
  } catch (error) { showToast(error.message); }
});
