const $ = (selector) => document.querySelector(selector);
let currentPage = 1;
let totalPages = 1;
let toastTimer;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;"
  }[char]));
}

function toast(message, error = false) {
  const el = $("#toast");
  if (!el) return;
  el.textContent = message;
  el.className = `toast show${error ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = "toast"; }, 4200);
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || data.message || "操作失败");
  return data;
}

function safeUrl(value) {
  try {
    const url = new URL(value, location.origin);
    return ["http:", "https:"].includes(url.protocol) ? url.href : "#";
  } catch { return "#"; }
}

function statusOptions(selected) {
  return ["待查看", "待跟进", "已跟进", "已报名", "已投标", "已放弃"].map((status) =>
    `<option value="${status}" ${status === selected ? "selected" : ""}>${status}</option>`
  ).join("");
}

async function loadItems() {
  const params = new URLSearchParams({
    q: $("#filter-q").value.trim(),
    region: $("#filter-region").value,
    category: $("#filter-category").value,
    status: $("#filter-status").value,
    unit: $("#unit").value,
    sort: $("#sort").value,
    page: currentPage,
    page_size: 20
  });
  const data = await api(`/api/items?${params}`);
  totalPages = Math.max(1, Math.ceil(data.total / data.page_size));
  currentPage = Math.min(currentPage, totalPages);
  $("#result-count").textContent = `共 ${data.total} 条食材相关采购信息`;
  $("#page-info").textContent = `第 ${currentPage} / ${totalPages} 页`;
  $("#prev-page").disabled = currentPage <= 1;
  $("#next-page").disabled = currentPage >= totalPages;
  $("#items-body").innerHTML = data.items.map((item) => {
    let links=[];
    try {links=JSON.parse(item.source_urls||"[]").filter(u=>u!==item.url)}catch{}
    const refs=links.map(u=>`<a target="_blank" rel="noopener noreferrer" href="${escapeHtml(safeUrl(u))}">${escapeHtml(safeUrl(u).split("/")[2]||"来源")}</a>`).join(" · ");
    let keywords = [];
    try { keywords = JSON.parse(item.matched_keywords || "[]"); } catch {}
    const deadline = item.deadline ? `<span class="tag amber">响应截止参考：${escapeHtml(item.deadline)}</span>` : "";
    return `<tr data-id="${item.id}">
      <td><div class="tender-title"><a href="${escapeHtml(safeUrl(item.url))}" target="_blank" rel="noopener">${escapeHtml(item.title)}</a></div>
        <div class="meta">${escapeHtml(item.source_name)} · ${refs}</div>
        <div class="tender-summary">${escapeHtml(item.summary || "详情请查看官方公告原文。")}</div>
        <div style="margin-top:7px">${deadline}${keywords.slice(0, 4).map((k) => `<span class="tag">${escapeHtml(k)}</span>`).join("")}</div>
        <div class="meta">${item.file_date?'领文件 / 报名截止 '+escapeHtml(item.file_date):''} ${item.open_date?'　开标 '+escapeHtml(item.open_date):''}</div>
        <div class="meta"><span class="tag">${item.rank} 分</span>${escapeHtml(item.reason)}</div>
        <div class="notify-state">${item.notified ? "已发送到企业微信群" : "尚未发送提醒"}</div></td>
      <td><span class="tag">${escapeHtml(item.region)}</span><br><span class="meta">${escapeHtml(item.unit)}</span><br><span class="meta">${escapeHtml(item.category)}</span></td>
      <td class="meta">${escapeHtml(item.buyer || "以公告原文为准")}</td>
      <td class="meta">${escapeHtml(item.publish_date || "待识别")}</td>
      <td><select class="row-status" data-id="${item.id}" aria-label="更新状态">${statusOptions(item.status)}</select></td>
      <td><div class="row-actions"><a class="button primary small" href="/desk?item=${item.id}">读标</a><button class="button secondary small notify-btn" data-id="${item.id}">发到群里</button><a class="button secondary small" href="${escapeHtml(safeUrl(item.url))}" target="_blank" rel="noopener">查看来源</a></div></td>
    </tr>`;
  }).join("");
  $("#empty-state").hidden = data.items.length > 0;
  document.querySelectorAll(".row-status").forEach((select) => {
    select.addEventListener("change", async () => {
      try {
        await api(`/api/items/${select.dataset.id}`, {method: "PATCH", headers: {"Content-Type": "application/json"}, body: JSON.stringify({status: select.value})});
        toast("状态已更新");
      } catch (error) { toast(error.message, true); }
    });
  });
  document.querySelectorAll(".notify-btn").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await api(`/api/items/${button.dataset.id}/notify`, {method: "POST"});
        toast("已发送到企业微信群");
        loadItems(); loadStats();
      } catch (error) { toast(error.message, true); }
      finally { button.disabled = false; }
    });
  });
}

async function loadStats() {
  const data = await api("/api/stats");
  $("#stat-today").textContent = data.today;
  $("#stat-total").textContent = data.total;
  $("#stat-unnotified").textContent = data.unnotified;
  $("#stat-following").textContent = data.following;
  if(data.runs.length) {
    const r=data.runs[0];
    $("#health-line").textContent=(r.finished_at||r.started_at||"").replace("T"," ")+" · "+r.status+" · "+(r.message||"正在检查各渠道").split("；").pop();
  }
  $("#run-list").innerHTML = data.runs.length ? data.runs.map((run) => `<div class="run-row">
    <div class="run-time">${escapeHtml(run.started_at.replace("T", " ").slice(0, 19))}</div>
    <div class="run-status">${escapeHtml(run.status)}</div>
    <div class="run-message">${escapeHtml(run.message || "正在采集，请稍候…")}</div>
  </div>`).join("") : '<div class="empty-state">暂无采集记录，点击“立即采集”开始。</div>';
  if (data.collecting) $("#collect-now").textContent = "正在采集…";
  else $("#collect-now").textContent = "立即采集";
}

function bindIndexPage() {
  if (!$("#filter-q")) return;
  ["#unit","#sort","#filter-q", "#filter-region", "#filter-category", "#filter-status"].forEach((selector) => {
    $(selector).addEventListener(selector === "#filter-q" ? "input" : "change", () => { currentPage = 1; loadItems().catch((e) => toast(e.message, true)); });
  });
  $("#prev-page").addEventListener("click", () => { if (currentPage > 1) { currentPage--; loadItems(); } });
  $("#next-page").addEventListener("click", () => { if (currentPage < totalPages) { currentPage++; loadItems(); } });
  $("#collect-now").addEventListener("click", async () => {
    try {
      await api("/api/collect", {method: "POST"});
      toast("采集任务已启动，完成后会自动刷新");
      $("#collect-now").disabled = true;
      setTimeout(() => { $("#collect-now").disabled = false; loadStats().catch(() => {}); loadItems().catch(() => {}); }, 12000);
      const timer = setInterval(() => {
        api("/api/stats").then((data) => {
          if (!data.collecting) { clearInterval(timer); $("#collect-now").disabled = false; loadStats(); loadItems(); }
        }).catch(() => {});
      }, 5000);
    } catch (error) { toast(error.message, true); }
  });
  loadStats().catch((e) => toast(e.message, true));
  loadItems().catch((e) => toast(e.message, true));
}

async function bindSettingsPage() {
  if (!$("#settings-form")) return;
  try {
    const settings = await api("/api/settings");
    for(const k of ["EMAIL_USER","SMTP_SERVER","EMAIL_TO","SMTP_PORT","lookback"]) if(settings[k]) $("#"+k).value=settings[k];
    $("#pdf_enabled").checked=settings.pdf_enabled!=="0";
    $("#mail_enabled").checked=settings.mail_enabled==="1";
    if(settings.has_robot) $("#wecom-webhook").placeholder="已保存，留空保持不变";
    if(settings.has_smtp) $("#EMAIL_PASS").placeholder="已保存，留空保持不变";
    $("#notify-enabled").checked = settings.notify_enabled === "1";
    $("#auto-collect-enabled").checked = settings.auto_collect_enabled === "1";
    $("#collect-times").value = settings.collect_times || "08:30,17:00";
    $("#keywords").value = JSON.parse(settings.keywords || "[]").join("\n");
    $("#exclude-keywords").value = JSON.parse(settings.exclude_keywords || "[]").join("\n");
  } catch (error) { toast(error.message, true); }
  $("#settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      ...Object.fromEntries(["SMTP_PORT","SMTP_SERVER","EMAIL_USER","EMAIL_PASS","EMAIL_TO","lookback"].map(k=>[k,$("#"+k).value])),
      pdf_enabled:$("#pdf_enabled").checked,mail_enabled:$("#mail_enabled").checked,
      wecom_webhook: $("#wecom-webhook").value.trim(),
      notify_enabled: $("#notify-enabled").checked,
      auto_collect_enabled: $("#auto-collect-enabled").checked,
      collect_times: $("#collect-times").value,
      keywords: $("#keywords").value.split(/\n+/),
      exclude_keywords: $("#exclude-keywords").value.split(/\n+/),
      new_password: $("#new-password").value
    };
    try {
      await api("/api/settings", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
      $("#new-password").value = "";
      for(const k of ["EMAIL_PASS","wecom-webhook"]){if($("#"+k).value)$("#"+k).placeholder="已保存，留空保持不变";$("#"+k).value=""}
      $("#settings-message").textContent = "设置已保存";
      toast("设置已保存");
    } catch (error) { toast(error.message, true); }
  });
}

document.addEventListener("DOMContentLoaded", () => { bindIndexPage(); bindSettingsPage(); });
