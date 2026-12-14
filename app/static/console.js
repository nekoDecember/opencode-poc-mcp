"use strict";
const $ = s => document.querySelector(s);
const groups = {
  all: "すべて", docs: "資料検索", image: "画像・手順書", repo: "Git", daily: "日報",
  browser: "ブラウザ", search: "外部検索", mcp: "システム", custom:"追加したツール"
};
const icons = {
  custom:"M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18",
  sliders:"M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0",
  docs_index:"M5 3h10l4 4v4m-5-8v5h5M5 3v18h7M8 12h4M8 16h3m7-2v7m-3.5-3.5h7",
  docs_search:"M5 3h10l4 4v4M14 3v5h5M5 3v18h6M17.5 15.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M17 18l4 4",
  screenshot_list:"M5 3h14q2 0 2 2v11H3V5q0-2 2-2M3 13l5-5 5 5 3-3 5 4M6 20h12",
  screenshot_latest:"M3 8V4h5m8 0h5v4m0 8v4h-5m-8 0H3v-4M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  artifact_list:"M3 7V5q0-1 1-1h5l3 3h8q1 0 1 1v11H3zM3 11h18",
  image_redact:"M3 5h18v14H3zM7 10h10v4H7zM10 10v4m4-4v4",
  image_annotate:"M4 16 16 4l4 4L8 20H4zM14 6l4 4",
  all: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  docs:"M4 4q4-2 8 1 4-3 8-1v15q-4-2-8 1-4-3-8-1zM12 5v15",
  image:"M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM3 17l5-5 4 4 4-5 5 6M16 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
  repo:"M6 3v12M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0M21 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0M18 9c0 7-7 3-10 7",
  daily:"M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4M17 3v4M3 10h18M9 15l2 2 4-4",
  browser:"M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M3 9h18M6 6.5h.2m2.8 0h.2",
  search:"M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5",
  mcp:"M3 12h5l2-8 4 16 2-8h5",
  check:"M4 12l5 5L20 6", close:"M6 6l12 12M6 18L18 6",
  logout:"M10 4H4v16h6M9 12h12m-5-5 5 5-5 5",
  lock:"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3",
  refresh:"M20 11a8 8 0 1 0-2 7M20 4v7h-7",
  copy:"M9 9h12v12H9zM6 15H3V3h12v3"
};
function element(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function icon(key) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  for (const [k,v] of Object.entries({width:18,height:18,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor",
    "stroke-width":1.8,"stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":true})) svg.setAttribute(k,v);
  const path = document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",icons[key]);
  svg.append(path);
  return svg;
}
for (const el of document.querySelectorAll("[data-icon]")) el.prepend(icon(el.dataset.icon));
function group(tool) {
  if (tool.custom) return "custom";
  const prefix = tool.name.split("_")[0];
  if (prefix === "external") return "search";
  return ["screenshot","manual","artifact"].includes(prefix) ? "image" : prefix;
}

let model, disabled, active = "all", busy = false, timer;
let key = location.hash.slice(1) || sessionStorage.getItem("mcp-key");
if (location.hash) history.replaceState(null, "", location.pathname);
function notify(message, error=false) {
  const notice = $("#notice");
  notice.hidden = false;
  notice.classList.toggle("error",error);
  notice.textContent = message;
  clearTimeout(timer);
  if (error) {
    const dismiss = element("button","閉じる");
    dismiss.onclick = () => notice.hidden = true;
    notice.append(dismiss);
  } else timer = setTimeout(() => notice.hidden = true, 3500);
}
function logout() {
  sessionStorage.removeItem("mcp-key");
  key = null;
  document.dispatchEvent(new Event("console-logout"));
  $("#detail").close();
  $("#python-dialog").close();
  $("#python-code").value = $("#python-code").defaultValue;
  $("#login").hidden = false;
  for (const el of document.querySelectorAll("nav,#connection,#tools,#settings,#docs,#pending")) el.hidden = true;
  model = null;
}
function dirty() {
  return model ? model.tools.filter(t => disabled.has(t.name) === t.enabled).length : 0;
}
async function request(change) {
  if (busy) return;
  busy = true;
  $("main").inert = true;
  try {
    const options = {headers: {Authorization: "Bearer " + key}, signal: AbortSignal.timeout(180000)};
    if (change) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify({...change,revision:model.revision});
    }
    const response = await fetch("/admin/api",options);
    if (response.status === 401) logout();
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    model = data;
    disabled = new Set(model.tools.filter(t=>!t.enabled).map(t=>t.name));
    sessionStorage.setItem("mcp-key",key);
    $("#live").textContent = "稼働中";
    $("#live").classList.remove("error");
    $("#connection").hidden = $("nav").hidden = false;
    if (!$("nav").querySelector("[aria-current]")) show("tools");
    else show($("nav [aria-current]").dataset.page);
    render();
    if (change) notify(change.source ? "索引を更新しました。" : "保存しました。一覧が変わらない場合はOpenCodeを再接続してください。");
    return true;
  } catch (err) {
    if (change?.action === "add" && model) {
      $("#python-error").textContent = err.message;
      return false;
    }
    if (!model) $("#login").hidden = false;
    $("#live").textContent = "要確認";
    $("#live").classList.add("error");
    notify(err instanceof TypeError || err instanceof SyntaxError ? "サーバーに接続できません。再読み込みしてください。" : err.message,true);
  } finally {
    $("main").inert = busy = false;
  }
}
function show(page) {
  for (const tab of document.querySelectorAll("nav button")) {
    const current = tab.dataset.page === page;
    if (current) tab.setAttribute("aria-current","page");
    else tab.removeAttribute("aria-current");
    $("#"+tab.dataset.page).hidden = !current;
  }
}
function details(tool) {
  const info = $("#info");
  info.replaceChildren(element("h2",tool.name),element("p",tool.description),
    element("p",tool.read ? "参照のみ" : "変更、操作、通信のいずれかを伴います。"));
  if (!tool.configured) info.append(element("p","利用に必要な設定が不足しています。接続設定を確認してください。"));
  if (tool.name === "repo_commit") info.append(element("p","repo_push が無効なら push=false で保存できます。"));
  if (tool.name === "mcp_status") info.append(element("p","起動診断に使うため、常に有効です。"));
  const schema = tool.schema;
  const required = schema.required || [];
  for (const [name, param] of Object.entries(schema.properties || {})) {
    info.append(element("h3",name + (required.includes(name) ? "（必須）":"（任意）")),
      element("pre",JSON.stringify(param,null,2)));
  }
  if (schema.$defs) info.append(element("pre",JSON.stringify(schema.$defs,null,2)));
  if (!Object.keys(schema.properties || {}).length) info.append(element("p","引数はありません。"));
  if (tool.custom) {
    const remove = element("button","ツールを削除","btn");
    remove.onclick = async () => {
      if (dirty()) return alert("変更を保存するか、元に戻してから削除してください。");
      if (!confirm(tool.name+" を削除しますか？ 登録したコードも削除されます。")) return;
      $("#detail").close();
      await request({action:"delete",name:tool.name});
    };
    info.append(remove);
  }
  $("#detail").showModal();
}
function renderRows() {
  const query = $("#query").value.trim().toLowerCase();
  const filter = $("#filter").value;
  const matches = model.tools.filter(t =>
    (active==="all" || group(t)===active) &&
    (filter==="all" || (filter==="off")===disabled.has(t.name)) &&
    [t.name,t.description,groups[group(t)]].join(" ").toLowerCase().includes(query));
  const rows = $("#rows");
  rows.replaceChildren();
  for (const t of matches) {
    const enabled = !disabled.has(t.name);
    const row = element("div",undefined,"row" + (enabled!==t.enabled ? " changed":""));
    const name = element("button",undefined,"name");
    const tile = element("span",undefined,"tile "+group(t));
    tile.append(icon(icons[t.name] ? t.name : group(t)));
    name.append(tile,element("span",t.name));
    name.onclick = () => details(t);
    if (!t.configured) name.title = "未設定です。接続設定を確認してください。";
    const toggle = element("button",undefined,"switch");
    toggle.setAttribute("role","switch");
    toggle.setAttribute("aria-checked",enabled);
    toggle.setAttribute("aria-label",t.name);
    toggle.disabled = t.name === "mcp_status";
    if (toggle.disabled) toggle.title = "診断機能は常に有効です";
    toggle.onclick = () => {
      if (!disabled.has(t.name)) disabled.add(t.name);
      else disabled.delete(t.name);
      if (filter !== "all") return renderRows();
      toggle.setAttribute("aria-checked",!disabled.has(t.name));
      row.classList.toggle("changed", disabled.has(t.name) === t.enabled);
      updateSummary();
    };
    row.append(name,element("span",(t.configured ? "" : "未設定 · ")+t.description.split("。")[0]+"。","description"),toggle);
    rows.append(row);
  }
  if (!matches.length) rows.append(element("div","条件に合うツールはありません。","empty"));
  $("#count").textContent = matches.length + " 件";
  updateSummary();
}
function updateSummary() {
  const enabled = model.tools.length - disabled.size;
  // 円弧の丸い両端が、残り1件の隙間を埋めないようにする。
  const percent = 100 * enabled / model.tools.length;
  const arc = percent === 100 ? 100 : Math.max(0,percent - 100 * 7 / (2 * Math.PI * 30));
  $("#meter").setAttribute("stroke-dasharray", arc + " 100");
  $("#meter").setAttribute("visibility", enabled ? "visible" : "hidden");
  $("#enabled").textContent = enabled;
  $("#total").textContent = "/ " + model.tools.length;
  const changes = dirty();
  $("#pending").hidden = $("#save").disabled = !changes;
  $("#pending span").textContent = changes + " 件の変更";
}
function render() {
  const categories = $("#categories");
  const scroll = categories.scrollLeft;
  categories.replaceChildren();
  for (const [id,label] of Object.entries(groups)) {
    const count = model.tools.filter(t=>id==="all" || group(t)===id).length;
    const btn = element("button",label);
    btn.setAttribute("aria-pressed",active===id);
    btn.prepend(icon(id));
    btn.append(element("small",count));
    btn.onclick = () => {
      active = id;
      for (const item of categories.children) item.setAttribute("aria-pressed",item === btn);
      if (categories.scrollWidth > categories.clientWidth) {
        categories.scrollLeft += btn.getBoundingClientRect().left - categories.getBoundingClientRect().left
          - (categories.clientWidth - btn.clientWidth) / 2;
      }
      renderRows();
    };
    categories.append(btn);
  }
  categories.scrollLeft = scroll;
  renderRows();
  const status = model.status;
  const sources = $("#sources");
  sources.replaceChildren();
  for (const [source,info] of Object.entries(status.documents)) {
    const idx = info.index;
    const row = element("div",undefined,"source");
    const desc = element("div");
    desc.append(element("h2",source==="local" ? "手元の資料" : source));
    desc.append(element("p",idx.indexed_at_jst ?
      idx.files+" ファイル · "+idx.sections+" 節 · 除外 "+idx.skipped+" 件" : "索引はまだありません。"));
    if (idx.indexed_at_jst) desc.append(element("p","最終更新　"+new Date(idx.indexed_at_jst).toLocaleString("ja-JP",{timeZone:"Asia/Tokyo"})+"（日本時間）"));
    const btn = element("button",idx.indexed_at_jst ? "索引を更新" : "索引を作成","btn primary");
    if (disabled.has("docs_index")) {
      btn.disabled = true;
      desc.append(element("p","ツール管理で docs_index を有効にしてください。"));
    }
    btn.onclick = async () => {
      const text = btn.textContent;
      btn.textContent = "更新中…";
      await request({source});
      btn.textContent = text;
    };
    row.append(desc,btn);
    sources.append(row);
  }
  $("#endpoint").textContent = location.origin+"/mcp";
  model.opencode.servers["personal-poc"].url = $("#endpoint").textContent;
  $("#snippet").textContent = JSON.stringify({mcp:model.opencode},null,2);
  const checks = $("#checks");
  checks.replaceChildren();
  function check(label,state) {
    const row = element("div",undefined,"check");
    row.append(element("span",label),element("span",state));
    checks.append(row);
  }
  check("スクリーンショット",status.screenshots_readable?"読み取り可":"権限を確認");
  check("生成画像",status.artifacts_writable?"保存可":"権限を確認");
  for (const [repo,spec] of Object.entries(status.repositories)) {
    check("Git / "+repo,!spec.configured ? "URL未設定" : spec.cloned ? "作業コピーあり" : "未取得");
  }
  check("ブラウザの秘密値入力",status.browser_secret_origins_configured?"設定済み":"入力先または秘密値が未設定");
  check("Tavily",!status.external_search.enabled?"無効":status.external_search.key_set?"キー設定済み":"キー未設定");
}
for (const tab of document.querySelectorAll("nav button")) tab.onclick = () => {
  if (dirty() && tab.dataset.page !== "tools") return notify("変更を保存するか、元に戻してから移動してください。");
  show(tab.dataset.page);
};
$("#add-python").onclick = () => {
  if (dirty()) return notify("変更を保存するか、元に戻してから追加してください。");
  $("#python-error").textContent = "";
  $("#python-dialog").showModal();
  $("#python-code").select();
};
$("#register-python").onclick = async () => {
  const dialog = $("#python-dialog"), code = $("#python-code");
  dialog.inert = true;
  try {
    if (await request({action:"add",code:code.value})) {
      dialog.close();
      code.value = code.defaultValue;
      active = "custom";
      $("#query").value = "";
      $("#filter").value = "all";
      render();
    }
  } finally { dialog.inert = false; }
};
$("#filter").onchange = $("#query").oninput = renderRows;
$("#save").onclick = $("#apply").onclick = () => request({disabled:[...disabled]});
$("#preset").onchange = event => {
  const mode = event.target.value;
  event.target.value = "";
  if (!mode) return;
  if (mode === "all") disabled.clear();
  else for (const t of model.tools) {
    if (mode === "readonly" ? !t.read : !t.configured) disabled.add(t.name);
  }
  renderRows();
  notify(dirty() ? "選択を変更しました。保存すると反映されます。" : "保存済みの設定と同じです。");
};
$("#reset").onclick = () => {
  disabled = new Set(model.tools.filter(t=>!t.enabled).map(t=>t.name));
  renderRows();
};
$("#reload").onclick = () => request();
$("#logout").onclick = () => { if (!dirty() || confirm("変更を破棄してログアウトしますか？")) logout(); };
$("#top").onclick = () => window.scrollTo(0,0);
for (const btn of document.querySelectorAll(".copy button")) btn.onclick = async () => {
  try { await navigator.clipboard.writeText(btn.previousElementSibling.textContent); notify("コピーしました。"); }
  catch { notify("コピーできません。文字列を選択してコピーしてください。"); }
};
window.onbeforeunload = e => { if (dirty()) { e.preventDefault(); e.returnValue = true; } };
if (key) request();
else logout();
