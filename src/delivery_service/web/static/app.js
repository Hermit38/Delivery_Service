/* Веб-интерфейс Delivery Service: вызовы JSON API этого же origin.
 * Сессия — cookie, выставляется middleware автоматически на первый запрос. */

"use strict";

let page = 1;
const PAGE_SIZE = 10;

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => null);
  return { ok: response.ok, status: response.status, data };
}

function show(element, data, isError = false) {
  element.hidden = false;
  element.classList.toggle("error", isError);
  element.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
}

function showError(element, result) {
  const err = result.data && result.data.error;
  show(element, err ? `${result.status}: ${err.code} — ${err.message}` : `${result.status}: ${JSON.stringify(result.data)}`, true);
}

/* --- health --- */
async function checkHealth() {
  const badge = document.getElementById("health");
  try {
    const result = await api("/health");
    badge.textContent = result.ok ? "API: ok" : `API: ${result.status}`;
    badge.className = `badge ${result.ok ? "badge-ok" : "badge-fail"}`;
  } catch {
    badge.textContent = "API: недоступен";
    badge.className = "badge badge-fail";
  }
}

/* --- типы посылок --- */
async function loadTypes() {
  const result = await api("/parcel-types");
  if (!result.ok) return;
  for (const select of document.querySelectorAll(".parcel-types")) {
    for (const type of result.data) {
      const option = document.createElement("option");
      option.value = type.id;
      option.textContent = type.name;
      select.appendChild(option);
    }
  }
}

/* --- регистрация --- */
document.getElementById("register-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const out = document.getElementById("register-result");
  const form = event.target;
  const payload = {
    name: form.name.value,
    weight: Number(form.weight.value),
    type_id: Number(form.type_id.value),
    content_value_usd: Number(form.content_value_usd.value),
  };
  const result = await api("/parcels", { method: "POST", body: JSON.stringify(payload) });
  if (result.ok) {
    show(out, `201: посылка принята в обработку, id = ${result.data.id}`);
    loadParcels();
  } else {
    showError(out, result);
  }
});

/* --- список посылок --- */
async function loadParcels() {
  const params = new URLSearchParams({ page, page_size: PAGE_SIZE });
  const typeId = document.getElementById("filter-type").value;
  const hasCost = document.getElementById("filter-cost").value;
  if (typeId) params.set("type_id", typeId);
  if (hasCost) params.set("has_delivery_cost", hasCost);

  const result = await api(`/parcels?${params}`);
  const tbody = document.querySelector("#parcels-table tbody");
  tbody.innerHTML = "";
  if (!result.ok) {
    document.getElementById("page-info").textContent = "ошибка загрузки";
    return;
  }
  for (const parcel of result.data.items) {
    const row = document.createElement("tr");
    row.innerHTML = `
      <td></td>
      <td>${parcel.weight}</td>
      <td></td>
      <td>${parcel.content_value_usd}</td>
      <td>${parcel.delivery_cost}</td>
      <td>${parcel.company_id ?? "—"}</td>
      <td class="id-cell">${parcel.id}</td>`;
    row.children[0].textContent = parcel.name;
    row.children[2].textContent = parcel.type_name;
    tbody.appendChild(row);
  }
  const totalPages = Math.max(1, Math.ceil(result.data.total / PAGE_SIZE));
  document.getElementById("page-info").textContent =
    `стр. ${result.data.page} из ${totalPages} (всего ${result.data.total})`;
  document.getElementById("page-prev").disabled = page <= 1;
  document.getElementById("page-next").disabled = page >= totalPages;
}

document.getElementById("refresh-parcels").addEventListener("click", () => { page = 1; loadParcels(); });
document.getElementById("filter-type").addEventListener("change", () => { page = 1; loadParcels(); });
document.getElementById("filter-cost").addEventListener("change", () => { page = 1; loadParcels(); });
document.getElementById("page-prev").addEventListener("click", () => { if (page > 1) { page -= 1; loadParcels(); } });
document.getElementById("page-next").addEventListener("click", () => { page += 1; loadParcels(); });

/* --- посылка по id + привязка --- */
document.getElementById("get-parcel").addEventListener("click", async () => {
  const out = document.getElementById("parcel-result");
  const id = document.getElementById("parcel-id").value.trim();
  const result = await api(`/parcels/${id}`);
  result.ok ? show(out, result.data) : showError(out, result);
});

document.getElementById("bind-company").addEventListener("click", async () => {
  const out = document.getElementById("parcel-result");
  const id = document.getElementById("parcel-id").value.trim();
  const companyId = Number(document.getElementById("company-id").value);
  const result = await api(`/parcels/${id}/bind`, {
    method: "POST",
    body: JSON.stringify({ company_id: companyId }),
  });
  result.ok ? show(out, result.data) : showError(out, result);
});

/* --- ручной расчёт + статистика --- */
document.getElementById("run-calculation").addEventListener("click", async () => {
  const out = document.getElementById("ops-result");
  const result = await api("/tasks/calculate-delivery-cost", { method: "POST" });
  result.ok
    ? show(out, `200: стоимость рассчитана для ${result.data.processed} посылок`)
    : showError(out, result);
});

document.getElementById("get-stats").addEventListener("click", async () => {
  const out = document.getElementById("ops-result");
  const day = document.getElementById("stats-day").value;
  const result = await api(`/stats/delivery-costs${day ? `?day=${day}` : ""}`);
  result.ok ? show(out, result.data) : showError(out, result);
});

/* --- RAG-помощник --- */
document.getElementById("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const out = document.getElementById("ask-result");
  const question = event.target.question.value;
  const button = event.target.querySelector("button");
  button.disabled = true;
  button.textContent = "Думаю…";
  try {
    const result = await api("/support/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    out.hidden = false;
    out.classList.remove("error");
    if (!result.ok) {
      showError(out, result);
      return;
    }
    const sources = result.data.sources
      .map((s) => `<div class="source"><div class="source-title"></div><div></div></div>`)
      .join("");
    out.innerHTML = `<div class="answer"></div><h3>Источники</h3>${sources}`;
    out.querySelector(".answer").textContent = result.data.answer;
    result.data.sources.forEach((s, i) => {
      const block = out.querySelectorAll(".source")[i];
      block.querySelector(".source-title").textContent = `${s.section} (score: ${s.score})`;
      block.querySelector("div:last-child").textContent = s.text;
    });
  } finally {
    button.disabled = false;
    button.textContent = "Спросить";
  }
});

/* --- старт --- */
checkHealth();
loadTypes();
loadParcels();
