"use strict";

const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const state = {
  page: "overview", launchMode: "offline", selectedServer: "", servers: [], activeServer: "",
  config: {}, docs: [], selectedDoc: "about-project", busy: false, polling: false,
  lastCompletedJob: 0, logs: "", draft: {}, saving: null,
};
let dismissModal = null;
let priorFocus = null;
const selectControls = new Map();
let openSelect = null;

function closeSelect() {
  if (!openSelect) return;
  openSelect.trigger.setAttribute("aria-expanded", "false");
  openSelect.trigger.removeAttribute("aria-activedescendant");
  openSelect.menu.remove();
  delete openSelect.menu;
  openSelect = null;
}

function refreshSelects() {
  for (const [select, control] of selectControls) {
    if (!select.isConnected) {
      if (openSelect === control) closeSelect();
      selectControls.delete(select);
      continue;
    }
    control.trigger.firstElementChild.textContent = select.selectedOptions[0]?.textContent || "请选择";
    control.trigger.disabled = select.disabled;
    if (select.disabled && openSelect === control) closeSelect();
  }
}

function showSelect(control) {
  closeSelect();
  const {select, trigger} = control;
  if (select.disabled) return;
  const menu = document.createElement("div");
  menu.className = "select-menu";
  menu.id = trigger.getAttribute("aria-controls");
  menu.setAttribute("role", "listbox");
  menu.setAttribute("aria-label", trigger.getAttribute("aria-label"));
  menu.onmousedown = event => event.preventDefault();
  for (const [index, option] of Array.from(select.options).entries()) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "select-option";
    item.id = `${menu.id}-${index}`;
    item.tabIndex = -1;
    item.setAttribute("role", "option");
    item.setAttribute("aria-selected", String(option.selected));
    item.disabled = option.disabled;
    item.textContent = option.textContent;
    item.onclick = event => {
      event.preventDefault();
      closeSelect();
      if (select.selectedIndex !== index) {
        select.selectedIndex = index;
        select.dispatchEvent(new Event("change", {bubbles: true}));
      }
      trigger.focus();
    };
    menu.append(item);
  }
  (trigger.closest(".modal-card") || document.body).append(menu);
  const rect = trigger.getBoundingClientRect();
  menu.style.width = `${rect.width}px`;
  menu.style.left = `${Math.max(8, Math.min(rect.left, innerWidth - rect.width - 8))}px`;
  const below = innerHeight - rect.bottom - 12;
  const above = rect.top - 12;
  const downward = below >= Math.min(menu.scrollHeight, 280) || below >= above;
  menu.style.maxHeight = `${Math.min(280, Math.max(48, downward ? below : above))}px`;
  menu.style.top = `${downward ? rect.bottom + 4 : rect.top - menu.offsetHeight - 4}px`;
  Object.assign(control, {menu, active: Math.max(0, select.selectedIndex)});
  openSelect = control;
  trigger.setAttribute("aria-expanded", "true");
  highlightSelect(control.active);
}

function highlightSelect(index) {
  const control = openSelect;
  if (!control) return;
  control.active = index;
  Array.from(control.menu.children).forEach((item, number) => item.classList.toggle("active", number === index));
  const item = control.menu.children[index];
  if (item) {
    control.trigger.setAttribute("aria-activedescendant", item.id);
    const top = item.offsetTop;
    const bottom = top + item.offsetHeight;
    if (top < control.menu.scrollTop) control.menu.scrollTop = top - 4;
    if (bottom > control.menu.scrollTop + control.menu.clientHeight) {
      control.menu.scrollTop = bottom - control.menu.clientHeight + 4;
    }
  }
}

function enhanceSelects() {
  for (const select of $$("select.winui-select")) {
    if (selectControls.has(select)) continue;
    const label = select.labels[0];
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.id = select.id + "Trigger";
    trigger.className = "select-trigger";
    trigger.setAttribute("role", "combobox");
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", select.id + "Options");
    trigger.setAttribute("aria-label", label?.textContent.trim() || select.getAttribute("aria-label"));
    if (label) label.htmlFor = trigger.id;
    select.hidden = true;
    const value = document.createElement("span");
    trigger.append(value);
    select.after(trigger);
    const control = {select, trigger};
    selectControls.set(select, control);
    trigger.onclick = event => {
      event.preventDefault();
      if (openSelect === control) closeSelect();
      else showSelect(control);
    };
    let search = "";
    let searchTime = 0;
    trigger.onkeydown = event => {
      if (event.key === "Tab") {
        closeSelect();
        return;
      }
      if (event.key === "Escape" && openSelect === control) {
        event.preventDefault();
        event.stopPropagation();
        closeSelect();
        return;
      }
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
      if (!["ArrowDown", "ArrowUp", "Home", "End", "Enter", " "].includes(event.key) && event.key.length !== 1) return;
      event.preventDefault();
      const wasOpen = openSelect === control;
      if (!wasOpen) showSelect(control);
      if (!wasOpen && ["Enter", " "].includes(event.key)) return;
      if (["Enter", " "].includes(event.key)) { control.menu.children[control.active]?.click(); return; }
      const options = Array.from(select.options);
      const enabled = options.map((option, index) => option.disabled ? -1 : index).filter(index => index >= 0);
      const position = enabled.indexOf(control.active);
      let index = control.active;
      if (event.key === "ArrowDown") index = enabled[Math.min(enabled.length - 1, position + 1)];
      else if (event.key === "ArrowUp") index = enabled[Math.max(0, position - 1)];
      else if (event.key === "Home") index = enabled[0];
      else if (event.key === "End") index = enabled.at(-1);
      else {
        search = Date.now() - searchTime < 700 ? search + event.key : event.key;
        searchTime = Date.now();
        const match = enabled.find(number => options[number].textContent.toLowerCase().startsWith(search.toLowerCase()));
        if (match !== undefined) index = match;
      }
      if (index !== undefined) highlightSelect(index);
    };
    select.addEventListener("change", refreshSelects);
  }
  refreshSelects();
}

document.addEventListener("pointerdown", event => {
  if (openSelect && !openSelect.menu.contains(event.target) &&
      !openSelect.trigger.contains(event.target) && event.target.closest("label")?.control !== openSelect.trigger) {
    closeSelect();
  }
});
document.addEventListener("focusin", event => {
  if (openSelect && event.target !== openSelect.trigger) closeSelect();
});
document.addEventListener("scroll", event => {
  if (openSelect && !openSelect.menu.contains(event.target)) closeSelect();
}, true);
window.addEventListener("resize", closeSelect);

async function api(path, body) {
  const options = {cache: "no-store"};
  if (body !== undefined) {
    options.method = "POST";
    options.headers = {"Content-Type": "application/json", "X-BF1-Token": $('meta[name="bf1-token"]').content};
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!result.ok) throw new Error(result.msg || "请求失败");
  return result;
}

function toast(message, error = false) {
  const element = document.createElement("div");
  element.className = `toast ${error ? "err" : "ok"}`;
  element.textContent = message;
  $("#toastContainer").append(element);
  setTimeout(() => element.remove(), 4200);
}

async function perform(path, body = {}, options = {}) {
  try {
    const result = await api(path, body);
    if (result.data?.cancelled) return result;
    if (!options.quiet) toast(result.msg);
    if (options.config) await loadConfig();
    if (options.servers) await loadServers();
    await refreshStatus();
    return result;
  } catch (error) {
    toast(error.message, true);
    throw error;
  }
}

function closeModal() {
  closeSelect();
  $("#modalBackdrop").classList.add("hidden");
  dismissModal = null;
  priorFocus?.focus();
}

function modal(title, body, footer) {
  priorFocus = document.activeElement;
  $("#modalTitle").textContent = title;
  $("#modalBody").innerHTML = body;
  $("#modalFooter").innerHTML = footer;
  $("#modalBackdrop").classList.remove("hidden");
  enhanceSelects();
  setTimeout(() => $("#modalBody input, #modalBody .select-trigger, #modalFooter button")?.focus(), 0);
}

function info(title, body) {
  modal(title, body, '<button class="btn btn-accent btn-sm" id="modalOk">知道了</button>');
  dismissModal = closeModal;
  $("#modalOk").onclick = closeModal;
}

function confirmAction(title, body, label = "确认") {
  return new Promise(resolve => {
    modal(title, body, `<button class="btn btn-surface btn-sm" id="modalCancel">取消</button><button class="btn btn-accent btn-sm" id="modalConfirm">${escapeHtml(label)}</button>`);
    const finish = answer => { closeModal(); resolve(answer); };
    dismissModal = () => finish(false);
    $("#modalCancel").onclick = dismissModal;
    $("#modalConfirm").onclick = () => finish(true);
  });
}

function navigate(page) {
  closeSelect();
  state.page = page;
  $$(".rail-item").forEach(button => button.classList.toggle("active", button.dataset.page === page));
  $$(".page").forEach(section => section.classList.toggle("active", section.id === `page-${page}`));
  $("#appShell").classList.toggle("is-overview", page === "overview");
  if (page === "console") loadConfig().catch(error => toast(error.message, true));
  if (page === "servers") loadServers().catch(error => toast(error.message, true));
  if (page === "about") loadUpdater().catch(error => toast(error.message, true));
}

function toggles() {
  $$(".winui-switch").forEach(input => {
    const text = input.parentElement.querySelector(".toggle-state");
    if (text) text.textContent = input.checked ? "开" : "关";
  });
}

function applyConfig(data) {
  state.config = data;
  data = {...data, ...state.draft};
  $$("[data-config]").forEach(input => {
    if (input.type === "checkbox") input.checked = Boolean(Number(data[input.dataset.config]));
    else input.value = data[input.dataset.config];
  });
  $("#rngBotCount").value = data.Count;
  $("#inpPlayerName").value = data.Name;
  $("#ovUnlock").checked = Boolean(data.UnlockAll);
  const storage = data.storage;
  $("#storageStatus").textContent = storage.db ? `已检测到 BF1Offline.db · ${storage.backups.length} 个备份` : `尚无进度数据库 · ${storage.backups.length} 个备份`;
  $("#licenseStatus").textContent = storage.license_cache ? "授权缓存存在" : "无授权缓存";
  $$("[data-config='draw_fps'], [data-config='dx12'], [data-config='max_fps'], [data-config='fullscreen']").forEach(input => input.disabled = !data.game_dir);
  toggles();
  renderPreset(data.preset);
  setLaunchMode(data.launch_mode || "offline");
  refreshSelects();
}

async function loadConfig() {
  const result = await api("/api/config/read");
  applyConfig(result.data);
}

function showSaveState(message, status = "saved") {
  for (const id of ["#consoleSaveHint", "#playerSaveHint"]) {
    $(id).textContent = message;
    $(id).dataset.state = status;
  }
  for (const id of ["#btnSaveSettings", "#btnSavePlayer"]) $(id).disabled = Boolean(state.saving);
}

function editConfig(values) {
  for (const [key, value] of Object.entries(values)) {
    if (value === state.config[key] && !state.saving) delete state.draft[key];
    else state.draft[key] = value;
  }
  if (Object.keys(state.draft).length) showSaveState("有未保存的更改", "dirty");
  else showSaveState("与已保存设置一致");
}

async function saveSettings() {
  if (state.saving) {
    await state.saving;
    if (Object.keys(state.draft).length) return saveSettings();
    return;
  }
  const values = {...state.draft};
  for (const input of $$("input[type='number'][data-config]")) {
    if (!Object.hasOwn(values, input.dataset.config) || input.disabled || input.validity.valid) continue;
    if (state.page === "console") {
      const details = input.closest("details");
      if (details) details.open = true;
      input.reportValidity();
    }
    showSaveState("保存失败 · 请检查数值", "error");
    const label = input.labels[0]?.querySelector("span")?.textContent || input.getAttribute("aria-label");
    throw new Error(`${label}需为 ${input.min}–${input.max} 之间的整数`);
  }
  const compatibilityOnly = Object.keys(values).length > 0 &&
    Object.keys(values).every(key => ["XPPerRank", "MaxRank"].includes(key));
  const save = async () => {
    try {
      const result = await api("/api/config/save", {...values,
        ...(values.ManualGroundRoute === 0 ? {confirm_route: true} : {})});
      for (const [key, value] of Object.entries(values)) {
        if (state.draft[key] === value) delete state.draft[key];
      }
      applyConfig(result.data);
      const message = compatibilityOnly ? "已保存 · Alpha 兼容配置" : "已保存 · 下次启动生效";
      showSaveState(Object.keys(state.draft).length ? "有未保存的更改" : message,
        Object.keys(state.draft).length ? "dirty" : "saved");
    } catch (error) {
      showSaveState("保存失败 · 请重试", "error");
      throw error;
    } finally {
      state.saving = null;
      $("#btnSaveSettings").disabled = false;
      $("#btnSavePlayer").disabled = false;
    }
  };
  state.saving = save();
  showSaveState("正在保存…", "saving");
  await state.saving;
  if (Object.keys(state.draft).length) return saveSettings();
}

function renderPreset(preset) {
  $$("[data-diff]").forEach(button => button.classList.toggle("active", Number(button.dataset.diff) === preset));
}

function setLaunchMode(value) {
  state.launchMode = value;
  $$("[data-launch-mode]").forEach(button => {
    const active = button.dataset.launchMode === value;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  const official = value === "official";
  $("#inpPlayerName").disabled = official;
  $("#ovUnlock").disabled = official;
  $("#launchModeHint").textContent = official ? "账号由 Steam / EA app 登录" : "昵称与全解设置用于离线插件";
  renderLaunch();
}

function renderLaunch() {
  const data = state.status;
  if (!data) return;
  $("#launchCapsuleText").textContent = state.launchMode === "official"
    ? (data.online_active ? "官方登录并启动" : "前往切换正版在线模式")
    : (data.offline_active ? "一键启动游戏" : "前往部署 v0.4 插件");
}

function renderJob(job) {
  const bar = $("#taskProgress");
  if (job.running && !job.total) bar.removeAttribute("value");
  else bar.value = job.total ? Math.round(job.done / job.total * 100) : 0;
  $("#taskMessage").textContent = job.message;
  $("#btnCancelDownload").classList.toggle("hidden", !job.running || !String(job.kind).includes("插件"));
  const busyButtons = ["#btnDownload", "#btnImportPlugin", "#btnDeployOffline", "#btnSwitchOnline", "#btnPickDir", "#btnStashThirdparty", "#btnRestoreThirdparty"];
  busyButtons.forEach(selector => $(selector).disabled = job.running);
  if (!job.running && job.id && job.id !== state.lastCompletedJob) {
    state.lastCompletedJob = job.id;
    toast(job.message, job.phase === "error");
    Promise.all([loadConfig(), loadUpdater()]).catch(error => toast(error.message, true));
    if (job.phase === "complete" && /更新|补丁|回滚/.test(job.kind)) {
      info("客户端资源已更新", "<p>关闭并重新打开客户端，使所有页面资源生效。</p>");
    }
  }
}

async function refreshStatus() {
  if (state.polling) return;
  state.polling = true;
  try {
    const {data} = await api("/api/status");
    state.status = data;
    $("#lblGameDir").textContent = data.game_dir || "未设定游戏目录";
    $("#lblGameDir").title = data.game_dir;
    $("#healthBadge").textContent = data.health;
    $("#payloadBadge").textContent = data.plugin_ready ? "v0.4 已就绪" : "插件未就绪";
    $("#overviewGameState").textContent = data.running ? "游戏运行中" : data.health;
    $("#procDot").className = `proc-dot ${data.running ? "online" : "offline"}`;
    $("#procStatusWrap").dataset.tip = data.running ? "游戏运行中" : "游戏未运行";
    $("#btnLaunch").classList.toggle("hidden", data.running);
    $("#runningCapsule").classList.toggle("hidden", !data.running);
    $("#btnStopGame").classList.toggle("hidden", !data.can_stop);
    $("#btnLaunch").disabled = data.job.running;
    renderLaunch();
    $("#tagOfflineActive").classList.toggle("hidden", !data.offline_active);
    $("#tagOnlineActive").classList.toggle("hidden", !data.online_active);
    $("#conflictAlertStrip").classList.toggle("hidden", !data.legacy.length);
    $("#conflictAlertText").textContent = data.legacy.length ? `发现 ${data.legacy.length} 个旧版残留文件` : "";
    $("#conflictTags").innerHTML = data.legacy.map(name => `<span class="conflict-tag">${escapeHtml(name)}</span>`).join("");
    $("#restoreStashStrip").classList.toggle("hidden", !data.stash_available);
    renderJob(data.job);
    renderPreset(data.preset);
    const logs = JSON.stringify(data.logs);
    if (logs !== state.logs) {
      $("#logDrawerBody").innerHTML = data.logs.map(log => `<div class="runtime-log"><span>${escapeHtml(log.time)}</span> ${escapeHtml(log.text)}</div>`).join("");
      $("#logLatestPreview").textContent = data.logs.at(-1)?.text || "就绪";
      $("#logDrawerBody").scrollTop = $("#logDrawerBody").scrollHeight;
      state.logs = logs;
    }
  } finally {
    state.polling = false;
  }
}

async function loadServers() {
  const {data} = await api("/api/servers/list");
  state.servers = data.items;
  state.activeServer = data.active;
  if (!state.servers.some(server => server.id === state.selectedServer)) state.selectedServer = data.active || data.items[0]?.id || "";
  renderServers();
}

function renderServers() {
  $("#serverCount").textContent = state.servers.length;
  $("#serverList").innerHTML = state.servers.map(server => `<article class="server-row ${server.id === state.selectedServer ? "selected" : ""}" data-server="${escapeHtml(server.id)}">
    <label class="server-select"><input type="radio" name="server" value="${escapeHtml(server.id)}" ${server.id === state.selectedServer ? "checked" : ""} aria-label="选择 ${escapeHtml(server.name)}" /><span><strong>${escapeHtml(server.name)}</strong><span class="server-address">${escapeHtml(server.host)} · ${server.port} ${server.mode ? "· " + escapeHtml(server.mode) : ""}</span><span class="server-note">${escapeHtml(server.note)}</span></span></label>
    <div class="server-actions"><span class="server-ping" data-ping-result="${escapeHtml(server.id)}"></span>${server.id === state.activeServer ? '<span class="meta-pill">默认</span>' : '<button class="btn btn-surface btn-sm" data-server-action="active">设为默认</button>'}<button class="btn btn-surface btn-sm" data-server-action="ping">测延迟</button><button class="ghost-link" data-server-action="edit">编辑</button><button class="ghost-link danger-text" data-server-action="delete">删除</button></div></article>`).join("") || '<div class="empty-state">暂无服务器，点击「新增服务器」添加。</div>';
}

function selectedServer() {
  const item = state.servers.find(server => server.id === state.selectedServer);
  if (!item) throw new Error("请先选择服务器");
  return item;
}

function editServer(server = {}) {
  modal(server.id ? "编辑服务器" : "新增服务器", `<form id="serverForm" class="server-form"><label>名称<input id="serverName" required maxlength="80" value="${escapeHtml(server.name)}" /></label><div class="field-grid"><label>IP 地址或主机名<input id="serverHost" required value="${escapeHtml(server.host)}" placeholder="127.0.0.1" /></label><label>端口<input id="serverPort" type="number" min="1" max="65535" required value="${server.port || 25200}" /></label></div><label>模式标签<input id="serverMode" maxlength="60" value="${escapeHtml(server.mode)}" placeholder="征服 / 行动 / 私服" /></label><label>备注<textarea id="serverNote" maxlength="300">${escapeHtml(server.note)}</textarea></label></form>`, '<button class="btn btn-surface btn-sm" id="serverCancel">取消</button><button class="btn btn-accent btn-sm" id="serverSave">保存</button>');
  dismissModal = closeModal;
  $("#serverCancel").onclick = closeModal;
  const save = async event => {
    event?.preventDefault();
    if (!$("#serverForm").reportValidity()) return;
    await perform("/api/servers/save", {id: server.id, name: $("#serverName").value, host: $("#serverHost").value,
      port: Number($("#serverPort").value), mode: $("#serverMode").value, note: $("#serverNote").value}, {servers: true});
    closeModal();
  };
  $("#serverSave").onclick = guard(save);
  $("#serverForm").onsubmit = guard(save);
}

async function restoreDb() {
  await loadConfig();
  const backups = state.config.storage.backups;
  if (!backups.length) throw new Error("没有可恢复的进度备份");
  modal("恢复进度备份", `<p>恢复前将自动备份当前进度。请先退出游戏。</p><select id="backupChoice" class="winui-select backup-choice" aria-label="进度备份">${backups.map(name => `<option>${escapeHtml(name)}</option>`).join("")}</select>`, '<button class="btn btn-surface btn-sm" id="restoreCancel">取消</button><button class="btn btn-accent btn-sm" id="restoreConfirm">恢复备份</button>');
  dismissModal = closeModal;
  $("#restoreCancel").onclick = closeModal;
  $("#restoreConfirm").onclick = guard(async () => {
    const backup = $("#backupChoice").value;
    await perform("/api/db/restore", {backup}, {config: true});
    closeModal();
  });
}

function renderDocs() {
  const search = $("#inpDocsSearch").value.toLowerCase();
  $("#treeVersionList").innerHTML = state.docs.filter(doc => (doc.title + doc.body).toLowerCase().includes(search))
    .map(doc => `<button class="tree-item ${state.selectedDoc === doc.id ? "active" : ""}" data-doc-id="${escapeHtml(doc.id)}">${escapeHtml(doc.title)}</button>`).join("");
  $$("[data-doc-id]").forEach(button => button.classList.toggle("active", button.dataset.docId === state.selectedDoc));
}

function showDoc(id) {
  state.selectedDoc = id;
  renderDocs();
  const about = id === "about-project";
  const doc = about ? {title: "关于 BF1-BOT", author: "NKBaa", date: "2026-12-14"} : state.docs.find(entry => entry.id === id);
  if (!doc) return;
  $("#docsReaderTitle").textContent = doc.title;
  $("#docsAuthor").textContent = doc.author;
  $("#docsDate").textContent = doc.date || "5161504 Alpha";
  $("#docsReaderBody").innerHTML = about ? `<div class="about-project"><h2>BF1-BOT</h2><p>面向《战地 1》离线人机插件 v0.4 的 Windows 桌面客户端。</p><div class="about-credit"><span>客户端制作</span><strong>NKBaa</strong></div><div class="about-credit"><span>BF1BOT 插件原作者</span><strong>Misaka_Mikoto_01</strong></div><div class="about-credit"><span>桌面客户端界面参考</span><strong>icarusky</strong></div><p>向 Misaka_Mikoto_01 与 icarusky 致敬，感谢他们对《战地 1》社区的贡献。</p><div class="button-row"><button class="btn btn-surface btn-sm" data-external="https://github.com/NKBaa/BF1-BOT">客户端源码</button><button class="btn btn-surface btn-sm" data-external="https://github.com/NKBaa/BF1-BOT-Plugins">插件下载</button><button class="ghost-link" data-external="https://github.com/icarusky1/BF1Bot-AI-Enhanced">参考项目</button></div></div>`
    : `<div class="document-text">${escapeHtml(doc.body)}</div>`;
}

async function loadDocs() {
  const {data} = await api("/api/changelog");
  state.docs = data.entries;
  $("#guideNotes").textContent = data.guide;
  showDoc(state.selectedDoc);
}

async function loadUpdater() {
  const {data} = await api("/api/updater/status");
  $("#btnApplyRemote").classList.toggle("hidden", !data.available);
  $("#btnRollbackUpdate").disabled = !data.rollback;
  if (data.available) {
    $("#remoteResultBox").classList.remove("hidden");
    $("#remoteResultBox").textContent = `发现客户端 v${data.available.version} · ${data.available.notes}`;
  }
}

function guard(action) {
  return async event => {
    try { await action(event); }
    catch (error) { if (!error.message) console.error(error); else toast(error.message, true); }
  };
}

function on(id, action) { $(id).onclick = guard(action); }

function bind() {
  $$(".rail-item").forEach(button => button.onclick = () => navigate(button.dataset.page));
  $$("[data-subtab]").forEach(button => button.onclick = () => {
    $$("[data-subtab]").forEach(tab => tab.classList.toggle("active", tab === button));
    $$(".subtab-panel").forEach(panel => panel.classList.toggle("active", panel.id === `subtab-${button.dataset.subtab}`));
  });
  $("#btnModalClose").onclick = () => dismissModal?.();
  $("#modalBackdrop").onclick = event => { if (event.target === $("#modalBackdrop")) dismissModal?.(); };
  document.addEventListener("keydown", event => {
    if ($("#modalBackdrop").classList.contains("hidden")) return;
    if (event.key === "Escape") dismissModal?.();
    if (event.key === "Tab") {
      const focusable = Array.from($("#modalBackdrop").querySelectorAll("button, input, select, textarea")).filter(el => !el.disabled && el.tabIndex >= 0);
      if (event.shiftKey && document.activeElement === focusable[0]) { focusable.at(-1).focus(); event.preventDefault(); }
      else if (!event.shiftKey && document.activeElement === focusable.at(-1)) { focusable[0].focus(); event.preventDefault(); }
    }
  });
  $("#btnToggleLog").onclick = () => {
    const collapsed = $("#logDrawer").classList.toggle("collapsed");
    $("#logToggleText").textContent = collapsed ? "展开" : "收起";
  };
  on("#btnWallpaperMenu", () => {
    modal("主页壁纸设置", '<p>选择本地 JPG、PNG 或 WEBP 图片作为概览页壁纸。</p><div class="button-row"><button class="btn btn-accent" id="pickBg">选择本地图片</button><button class="btn btn-surface" id="resetBg">恢复默认壁纸</button></div>', '<button class="btn btn-surface btn-sm" id="wallpaperClose">关闭</button>');
    dismissModal = closeModal;
    on("#wallpaperClose", closeModal);
    for (const [id, path] of [["#pickBg", "/api/ui/pick-bg"], ["#resetBg", "/api/ui/reset-bg"]]) on(id, async () => {
      await perform(path);
      $("#wallpaperLayer").style.backgroundImage = `url('/api/ui/bg?t=${Date.now()}')`;
    });
  });
  $$("[data-help='difficulty']").forEach(button => button.onclick = () => info("战场规模预设", '<ul class="modal-list"><li><strong>轻量 · 24 人</strong><span>适合较低硬件配置与小规模对局。</span></li><li><strong>标准 · 64 人</strong><span>默认开启刺刀冲锋。</span></li><li><strong>大战场 · 128 人</strong><span>推荐预设，30Hz 刷新率。</span></li><li><strong>刺刀混战 · 64 人</strong><span>独立预设槽位，可配合近战玩法。</span></li><li><strong>极限 60Hz · 255 人</strong><span>高负载预设，开启 60Hz 刷新率。</span></li></ul>'));
  $$("[data-diff]").forEach(button => button.onclick = guard(async () => {
    await saveSettings();
    await perform("/api/preset/apply", {index: Number(button.dataset.diff)}, {config: true});
  }));
  $$("[data-launch-mode]").forEach(button => button.onclick = () => {
    setLaunchMode(button.dataset.launchMode);
    editConfig({launch_mode: state.launchMode});
  });
  $("#inpPlayerName").oninput = event => {
    const value = event.target.value;
    $('[data-config="Name"]').value = value;
    editConfig({Name: value});
  };
  $("#ovUnlock").onchange = event => {
    editConfig({UnlockAll: Number(event.target.checked)});
    $('[data-config="UnlockAll"]').checked = event.target.checked;
    toggles();
  };
  for (const id of ["#btnSavePlayer", "#btnSaveSettings"]) on(id, async () => {
    await saveSettings();
  });
  on("#btnGameGuide", () => info("v0.4 局内指令说明", '<p>进入地图后使用聊天指令 <code>!setbot xx</code> 调整人机数量，最高 255 人。</p><p>按 Q 标记点位，队友人机会前往标记点。无线电请求医疗或弹药时，人机会尝试提供相应支援。</p><p>关闭全解以使用 Rank 渐进解锁。RSP 私服可在「联机服务器」设置 IP 和端口后直连启动。</p>'));
  on("#btnLaunch", async () => {
    await saveSettings();
    if (state.launchMode === "official" ? !state.status?.online_active : !state.status?.offline_active) { navigate("mode"); return; }
    await perform("/api/launch/start", {launch_mode: state.launchMode, connected: false});
  });
  on("#btnStopGame", async () => {
    if (await confirmAction("安全关闭游戏", "<p>将向游戏窗口发送正常关闭请求。</p>", "关闭游戏")) await perform("/api/launch/stop");
  });
  $$("[data-config]").forEach(input => input.oninput = input.onchange = () => {
    const key = input.dataset.config;
    const value = input.type === "checkbox" ? Number(input.checked)
      : input.type === "number" || ["fullscreen", "Enable60Hz"].includes(key)
        ? (input.value === "" ? "" : Number(input.value)) : input.value;
    if (key === "Count") {
      input.value = Math.max(0, Math.min(255, Math.round(value)));
      $("#rngBotCount").value = input.value;
    }
    if (key === "Name") $("#inpPlayerName").value = input.value;
    if (key === "UnlockAll") $("#ovUnlock").checked = input.checked;
    toggles();
    editConfig({[key]: key === "Count" ? Number(input.value) : value});
  });
  $("#rngBotCount").oninput = event => {
    $("#numBotCount").value = event.target.value;
    editConfig({Count: Number(event.target.value)});
  };
  $$("[data-step]").forEach(button => button.onclick = () => {
    const value = Math.max(0, Math.min(255, Number($("#numBotCount").value) + Number(button.dataset.step)));
    $("#numBotCount").value = value;
    $("#rngBotCount").value = value;
    editConfig({Count: value});
  });
  on("#btnUnlockRoute", async () => {
    if (await confirmAction("解锁地面寻路保护", "<p>v0.4 推荐保持 ManualGroundRoute=1。关闭可能影响地面寻路，确认解锁此设置？</p>", "解锁设置")) {
      $('[data-config="ManualGroundRoute"]').disabled = false;
      $("#btnUnlockRoute").classList.add("hidden");
    }
  });
  on("#btnRecommended", async () => {
    await saveSettings();
    await perform("/api/config/recommended", {}, {config: true});
  });
  for (const [id, path] of [["#btnBackup", "/api/db/backup"], ["#btnOpenGame", "/api/mode/open-dir"], ["#btnOpenConfig", "/api/config/open-file"], ["#btnClearLicense", "/api/cache/clear-license"]]) on(id, () => perform(path, {}, {config: true}));
  on("#btnRestoreDb", restoreDb);
  on("#btnResetDb", async () => {
    if (await confirmAction("重置 Rank 存档", "<p>当前进度将先备份，再移除 BF1Offline.db。下次进入游戏将重新生成进度。</p>", "备份并重置")) await perform("/api/db/reset", {}, {config: true});
  });
  for (const [id, path] of [["#btnPickDir", "/api/mode/pick-dir"], ["#btnDownload", "/api/plugin/start-download"], ["#btnImportPlugin", "/api/plugin/import-zip"], ["#btnCancelDownload", "/api/plugin/cancel-download"], ["#btnDeployOffline", "/api/mode/deploy-offline"], ["#btnSwitchOnline", "/api/mode/switch-online"], ["#btnStashThirdparty", "/api/mode/stash-legacy"], ["#btnRestoreThirdparty", "/api/mode/restore-legacy"]]) on(id, () => perform(path));
  on("#btnAddServer", () => editServer());
  on("#btnImportBat", () => perform("/api/servers/import-bat", {}, {servers: true}));
  on("#btnExportBat", () => perform("/api/servers/export-bat", {id: selectedServer().id}));
  on("#btnConnectServer", async () => {
    await perform("/api/servers/set-active", {id: selectedServer().id}, {servers: true});
    await saveSettings();
    await perform("/api/launch/start", {connected: true});
  });
  $("#serverList").onchange = event => {
    if (event.target.name === "server") { state.selectedServer = event.target.value; renderServers(); }
  };
  $("#serverList").onclick = guard(async event => {
    const button = event.target.closest("[data-server-action]");
    if (!button) return;
    const row = button.closest("[data-server]");
    const id = row.dataset.server;
    const server = state.servers.find(item => item.id === id);
    const action = button.dataset.serverAction;
    if (action === "edit") editServer(server);
    if (action === "delete" && await confirmAction("删除服务器", `<p>删除「${escapeHtml(server.name)}」？</p>`, "删除")) await perform("/api/servers/delete", {id}, {servers: true});
    if (action === "active") {
      await perform("/api/servers/set-active", {id}, {servers: true});
      state.selectedServer = id;
      renderServers();
    }
    if (action === "ping") {
      button.disabled = true;
      row.querySelector(".server-ping").textContent = "探测中…";
      try {
        const {data} = await api("/api/servers/ping", {id});
        row.querySelector(".server-ping").textContent = data.reachable ? `${data.ms} ms` : "端口不可达";
      } finally { button.disabled = false; }
    }
  });
  $("#docsTreeList").onclick = event => {
    const button = event.target.closest("[data-doc-id]");
    if (button) showDoc(button.dataset.docId);
  };
  $("#inpDocsSearch").oninput = renderDocs;
  $("#docsReaderBody").onclick = event => {
    const button = event.target.closest("[data-external]");
    if (button && window.pywebview) window.pywebview.api.open_external(button.dataset.external);
  };
  on("#btnCheckUpdate", async () => {
    const button = $("#btnCheckUpdate");
    button.disabled = true;
    button.textContent = "检查中…";
    try {
      const result = await perform("/api/updater/check", {}, {quiet: true});
      if (!result.data.available) {
        $("#remoteResultBox").classList.remove("hidden");
        $("#remoteResultBox").textContent = `当前已是最新客户端 v${result.data.current.version}`;
      }
      await loadUpdater();
    } finally { button.disabled = false; button.textContent = "检查更新"; }
  });
  on("#btnApplyRemote", () => perform("/api/updater/apply-remote"));
  on("#btnApplyLocalZip", () => perform("/api/updater/apply-local"));
  on("#btnRollbackUpdate", async () => {
    if (await confirmAction("回滚客户端", "<p>恢复最近一次更新前的客户端界面资源。</p>", "确认回滚")) await perform("/api/updater/rollback");
  });
}

function windowControls() {
  if (!window.pywebview) return;
  $("#windowControls").classList.remove("hidden");
  $("#btnWinMin").onclick = () => window.pywebview.api.win_minimize();
  $("#btnWinMax").onclick = () => window.pywebview.api.win_toggle_max();
  $("#btnWinClose").onclick = () => window.pywebview.api.win_close();
}

async function bootstrap() {
  bind();
  enhanceSelects();
  $("#wallpaperLayer").style.backgroundImage = "url('/api/ui/bg')";
  windowControls();
  window.addEventListener("pywebviewready", windowControls);
  await Promise.all([loadConfig(), loadServers(), loadDocs(), refreshStatus()]);
  showSaveState("设置已读取 · 修改后请保存");
  await refreshStatus();
  setInterval(() => refreshStatus().catch(error => {
    $("#logLatestPreview").textContent = `连接中断 · ${error.message}`;
  }), 2000);
}

bootstrap().catch(error => toast(error.message, true));
