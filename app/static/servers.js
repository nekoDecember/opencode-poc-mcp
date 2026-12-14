"use strict";
(() => {
  const source = $("#server-source"), name = $("#server-name"), save = $("#save-server");
  const result = $("#server-result"), picker = $("#config-file");
  let current, pending, generation = 0;
  const object = value => value && typeof value === "object" && !Array.isArray(value);
  function fail(message) { throw new Error(message); }

  // JSONCのコメントや既存の書式を残すため、各オブジェクトの開始位置だけを記録する。
  function parse(text) {
    const tokens = [...text.matchAll(/"(?:\\.|[^"\\])*"|\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|[^\s]/g)]
      .filter(t => !t[0].startsWith("//") && !t[0].startsWith("/*"));
    const openings = new Map(), stack = [];
    let clean = "", end = 0;
    for (const [i, token] of tokens.entries()) {
      const word = token[0];
      if (token.index > end) clean += " ";
      end = token.index + word.length;
      if (word === "{") {
        const entry = {offset:end, empty:tokens[i+1]?.[0] === "}", keys:new Set()};
        const parent = stack.at(-1);
        const key = tokens[i-1]?.[0] === ":" ? JSON.parse(tokens[i-2][0]) : null;
        if (!parent) openings.set("root",entry);
        if (parent === openings.get("root") && key === "mcp") openings.set("mcp",entry);
        if (parent === openings.get("mcp") && key === "servers") openings.set("servers",entry);
        stack.push(entry);
      }
      if (word === "}") stack.pop();
      if (word.startsWith('"') && tokens[i+1]?.[0] === ":" && stack.length) {
        const keys = stack.at(-1).keys, key = JSON.parse(word);
        if (keys.has(key)) fail("同じ項目が複数あります。設定を確認してください。");
        keys.add(key);
      }
      if (word === "," && ["}","]"].includes(tokens[i+1]?.[0]) &&
          !["{","[",","].includes(tokens[i-1]?.[0])) continue;
      clean += word;
    }
    const value = JSON.parse(clean);
    if (!object(value)) fail("設定は { } で囲んでください。");
    return {value, openings};
  }

  function config(text) {
    const {value, openings} = parse(text);
    if (value.mcp !== undefined && (!object(value.mcp) ||
        Object.values(value.mcp).some(v => ["local","remote"].includes(v?.type)))) {
      fail("OpenCode V2の mcp.servers 形式を選んでください。");
    }
    const servers = value.mcp?.servers;
    if (servers !== undefined && !object(servers)) fail("mcp.servers の形式を確認してください。");
    const first = openings.get(servers ? "servers" : value.mcp ? "mcp" : "root");
    return {text, servers:servers ?? {}, add(id, spec) {
      if (Object.hasOwn(servers ?? {},id)) fail("この登録名は使用中です。別の名前を入力してください。");
      const item = {[id]:spec};
      const block = servers ? item : value.mcp ? {servers:item} : {mcp:{servers:item}};
      const indent = "  ".repeat(servers ? 3 : value.mcp ? 2 : 1);
      const nl = text.includes("\r\n") ? "\r\n" : "\n";
      const lines = JSON.stringify(block,null,2).split("\n").slice(1,-1);
      const insert = lines.map(line => nl + indent + line.slice(2)).join("") +
        (first.empty ? nl + indent.slice(2) : ",");
      const next = text.slice(0,first.offset) + insert + text.slice(first.offset);
      if (!Object.hasOwn(parse(next).value.mcp.servers,id)) fail("設定を追加できません。");
      return next;
    }};
  }

  function candidate(input) {
    let id, spec;
    if (/^https?:\/\//i.test(input)) spec = {url:input};
    else {
      const data = parse(input).value;
      const entries = data.mcp?.servers ?? data.mcpServers ?? (data.url || data.command ? null : data);
      if (entries) {
        if (!object(entries) || Object.keys(entries).length !== 1) fail("追加するサーバーを1件だけ貼り付けてください。");
        [[id,spec]] = Object.entries(entries);
      } else spec = data;
    }
    if (!object(spec) || ("command" in spec) === ("url" in spec)) fail("URLか起動コマンドを確認してください。");
    const local = "command" in spec;
    const fields = local ? ["command","args","env","environment","cwd"] : ["url","headers","oauth"];
    const allowed = [...fields,"type","timeout","protocol","codemode","disabled"];
    if (Object.keys(spec).some(k => !allowed.includes(k))) fail("未対応の設定項目があります。OpenCode V2用の設定を確認してください。");
    if ("disabled" in spec && typeof spec.disabled !== "boolean") fail("disabled には true または false を指定してください。");
    if (local) {
      if ("cwd" in spec && typeof spec.cwd !== "string") fail("作業フォルダを文字列で指定してください。");
      if (spec.type && !["local","stdio"].includes(spec.type)) fail("起動方式を確認してください。");
      if (typeof spec.command === "string" && (spec.args === undefined || Array.isArray(spec.args))) {
        spec.command = [spec.command,...(spec.args ?? [])];
        delete spec.args;
      }
      if ("args" in spec || !Array.isArray(spec.command) || !spec.command.length ||
          spec.command.some(v => typeof v !== "string") || !spec.command[0].trim()) fail("起動コマンドと引数を確認してください。");
      if ("env" in spec) {
        if ("environment" in spec) fail("env と environment はどちらか一方を指定してください。");
        spec.environment = spec.env;
        delete spec.env;
      }
      spec.type = "local";
    } else {
      if (spec.type && !["remote","http","streamable-http"].includes(spec.type)) fail("接続方式を確認してください。");
      if (typeof spec.url !== "string" || !/^https?:\/\/[^\s]+$/i.test(spec.url)) fail("http または https のURLを入力してください。");
      const url = new URL(spec.url);
      if (url.username || url.password || url.hash) fail("認証情報と # を含まないURLを入力してください。");
      id ??= url.hostname.replace(/[^a-z0-9_-]+/gi,"-");
      spec.type = "remote";
    }
    for (const field of ["headers","environment"]) {
      if (field in spec && (!object(spec[field]) || Object.values(spec[field]).some(v => typeof v !== "string")))
        fail("ヘッダーと環境変数は名前と文字列の組で指定してください。");
    }
    return {id,spec};
  }

  function message(err) {
    return err instanceof SyntaxError ? "JSONの書き方を確認してください。" :
      err instanceof TypeError ? "URLまたは設定の形式を確認してください。" : err.message;
  }
  function update(auto=false) {
    save.disabled = true;
    pending = null;
    result.textContent = $("#server-preview").textContent = "";
    if (auto) name.value = "";
    if (!source.value.trim()) return;
    try {
      const {id,spec} = candidate(source.value.trim());
      if (auto) name.value = id ?? "";
      $("#server-preview").textContent = spec.command ?
        "OpenCodeがこのコマンドを実行します。信頼できる配布元か確認してください。\n" + JSON.stringify(spec.command) :
        "接続先　" + new URL(spec.url).origin;
      if (spec.disabled) $("#server-preview").textContent += "\nこの設定では自動接続が無効です。";
      if (!current) fail("設定ファイルを選ぶか、新規作成してください。");
      const key = name.value.trim();
      if (!/^[\w-]+$/.test(key) || ["__proto__","constructor","prototype"].includes(key))
        fail("登録名には半角英数字、ハイフン、アンダースコアを使ってください。");
      pending = {key, text:current.add(key,spec)};
      save.disabled = false;
    } catch (err) { result.textContent = message(err); }
  }
  function select(file) {
    current = file;
    const names = file ? Object.keys(file.servers) : [];
    $("#registered").textContent = file ? file.filename + "　登録済み " + names.length + "件　" + names.join("、") : "";
    save.textContent = file?.handle ? "追加して保存" : "追加してダウンロード";
    update();
  }
  async function load(file, handle, version) {
    if (!/^opencode\.jsonc?$/i.test(file.name)) fail("opencode.json または opencode.jsonc を選んでください。");
    const text = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
    if (version === generation) select({...config(text),filename:file.name,handle});
  }
  $("#pick-config").onclick = async () => {
    const version = ++generation;
    select(null);
    if (!window.showOpenFilePicker) return picker.click();
    try {
      const [handle] = await window.showOpenFilePicker();
      await load(await handle.getFile(),handle,version);
    } catch (err) { if (err.name !== "AbortError") result.textContent = message(err); }
  };
  picker.onchange = async () => {
    try { if (picker.files.length) await load(picker.files[0],null,generation); }
    catch (err) { result.textContent = message(err); }
    finally { picker.value = ""; }
  };
  $("#new-config").onclick = () => {
    generation++;
    select({...config("{}\n"),filename:"opencode.jsonc"});
  };
  source.oninput = () => update(true);
  name.oninput = () => update();
  $("#use-personal").onclick = () => {
    source.value = $("#snippet").textContent;
    update(true);
  };
  $("#clear-server").onclick = () => {
    source.value = "";
    update(true);
  };
  document.addEventListener("console-logout", () => {
    generation++;
    source.value = name.value = picker.value = "";
    select(null);
  });
  save.onclick = async () => {
    if (!pending || !current) return;
    const {key,text} = pending, {handle,filename} = current, version = generation;
    $("#add-server").inert = true;
    try {
      if (handle) {
        const writer = await handle.createWritable();
        try {
          const bytes = await (await handle.getFile()).arrayBuffer();
          if (new TextDecoder("utf-8",{ignoreBOM:true}).decode(bytes) !== current?.text || version !== generation)
            fail("ファイルが変更されています。選び直してください。");
          await writer.write(text);
          await writer.close();
        } catch (err) { await writer.abort().catch(() => {}); throw err; }
      } else {
        const link = element("a");
        link.href = URL.createObjectURL(new Blob([text],{type:"application/json"}));
        link.download = filename;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href),60000);
      }
      if (version !== generation) return;
      source.value = name.value = "";
      select({...config(text),filename,handle});
      result.textContent = key + (handle ? " を保存しました。" : " を追加したファイルをダウンロードしました。OpenCodeの設定先に配置してください。") +
        "OpenCodeを再起動し、/mcps で接続を確認してください。";
    } catch (err) {
      result.textContent = err instanceof DOMException ? "保存できませんでした。書き込み許可を確認してください。" : message(err);
    } finally { $("#add-server").inert = false; }
  };
})();
