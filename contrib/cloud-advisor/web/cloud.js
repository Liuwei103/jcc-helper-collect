/* 按需生成云端建议。只摘取白名单游戏信息，不读取画布、OCR 原文、日志或设备数据。 */
"use strict";
(() => {
  const providers = {
    openai:   { label: "OpenAI", url: "https://api.openai.com/v1", model: "gpt-4.1-mini" },
    deepseek: { label: "DeepSeek", url: "https://api.deepseek.com", model: "deepseek-flash" },
    custom:   { label: "第三方", url: "", model: "" },
  };
  const isInt = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;

  function summarize(game, fields, copies, comp) {
    // 按游戏资料库核对每个名字；不可直接序列化 S 或复制页面中的文本。
    const known = (dict) => (n) => typeof n === "string" && n.length <= 64 && !!n && Object.hasOwn(dict, n);
    const hero = known(game.rosterByName), item = known(game.itemByName), hex = known(game.hexByName);
    const names = (arr, test, n = 20) => Array.isArray(arr) ? arr.filter(test).slice(0, n) : [];
    const lines = [], add = (label, list) => { if (list.length) lines.push(label + "：" + list.join("、")); };
    const state = [];
    if (/^[1-9]-[1-9]$/.test(fields.stage)) state.push("阶段 " + fields.stage);
    if (isInt(fields.level, 1, 11)) state.push(fields.level + " 级");
    if (isInt(fields.xp, 0, 999) && isInt(fields.xpNeed, 1, 999)) state.push("经验 " + fields.xp + "/" + fields.xpNeed);
    if (isInt(fields.gold, 0, 999)) state.push(fields.gold + " 金");
    if (isInt(fields.hp, 0, 999)) state.push("血量 " + fields.hp);
    const chain = { 2: "2", 3: "3–4", 5: "5+" }[Math.abs(fields.streak)];
    if (chain) state.push((fields.streak > 0 ? "连胜 " : "连败 ") + chain);
    add("当前局面", state);

    const field = names(game.boardNow?.names, hero);
    const sure = new Set(names(game.boardNow?.sure, hero));
    add("场上识别", field.filter(n => sure.has(n)));
    add("可能在场（待核实）", field.filter(n => !sure.has(n)));
    const owned = Object.keys(copies).filter(n => hero(n) && isInt(copies[n], 1, 99)).slice(0, 32);
    add("已有棋子（含备战席）", owned.map(n => {
      const count = copies[n], gear = names(game.equipped[n], item, 3);
      const stars = game.seenOnly[n] ? "星级和张数未知" : (count >= 9 ? "3" : count >= 3 ? "2" : "1") + "星，共" + count + "张";
      return n + "（" + [stars, ...gear].join("，") + "）";
    }));
    const shop = names(game.shopNow, hero, 5);
    add("商店", shop.map(n => n + (isInt(game.rosterByName[n].cost, 1, 9) ? "(" + game.rosterByName[n].cost + "费)" : "")));
    const gear = map => Object.entries(map).filter(([n, v]) => item(n) && isInt(v, 1, 99))
      .slice(0, 24).map(([n, v]) => n + "×" + v);
    add("散件", gear(game.parts));
    add("未佩戴成装", gear(game.finished));
    add("候选海克斯（非已选）", [...new Set([...names(game.ocrHexes, hex), ...names(game.manualHexes, hex)])].slice(0, 12));
    if (comp && game.comps.includes(comp)) {
      const list = comp.heroes.filter(h => hero(h.name)).slice(0, 16);
      add("目标阵容", list.map(h => {
        const note = [h.carry ? "主C" : h.subCarry ? "副C" : "", h.star === 3 ? "追三" : "",
          ...names(comp.items?.[h.name], item, 3)].filter(Boolean);
        return h.name + (note.length ? "（" + note.join("，") + "）" : "");
      }));
    }
    if (!lines.length) return "";
    const meta = game.stats?.meta || {};
    if (isInt(meta.setId, 1, 999)) {
      const patch = /^[0-9][.a-z0-9]{1,15}$/i.test(meta.version) ? " · 补丁 " + meta.version : "";
      lines.unshift("金铲铲之战 S" + meta.setId + patch);
    }
    // 局部参考来自本地算法，不把场面猜测或模型估算当成胜率或已执行操作。
    const rec = owned.length && game.adv && game.advRes;
    if (rec) {
      const allowed = new Set([...owned, ...field]);
      add("本地建议上场", names(rec.im?.board?.names, n => hero(n) && allowed.has(n)));
      add("本地建议买入", (rec.cards || []).filter(c => c.verdict === "buy" && shop.includes(c.name)).slice(0, 5).map(c => c.name));
      add("本地建议配装", (rec.plan?.give || []).filter(g => allowed.has(g.hero) && item(g.item))
        .slice(0, 6).map(g => g.item + "→" + g.hero));
      add("本地补强候选", names((rec.im?.list || []).filter(c => !c.inShop).map(c => c.name), hero, 4));
    }
    const summary = lines.join("\n");
    if (summary.length > 8000) throw new Error("局面内容超过 8000 字，请清理多余记录后重试。");
    return summary;
  }

  if (typeof module === "object" && module.exports) { module.exports = { summarize }; return; }
  const el = id => document.getElementById("cloud" + id);
  const provider = el("Provider"), style = el("Style"), url = el("Url"), model = el("Model"), key = el("Key");
  const show = (msg, kind = "") => { el("Status").textContent = msg; el("Status").dataset.kind = kind; };
  let active = null, preview = null;
  function setPanel(open) {
    el("Fields").hidden = !open;
    el("Setup").setAttribute("aria-expanded", String(open));
    el("Setup").textContent = open ? "收起设置" : "接口设置";
  }
  function updateBadge() {
    const ready = !!(url.value.trim() && model.value.trim() && key.value.trim());
    el("Badge").textContent = ready ? providers[provider.value].label + " · 已填写" : "未配置";
  }
  function changeProvider() {
    const id = provider.value;
    key.value = "";
    url.value = providers[id].url;
    model.value = providers[id].model;
    url.readOnly = id !== "custom";
    el("UrlTip").hidden = id !== "custom";
    style.value = "chat_completions";
    style.disabled = el("Responses").disabled = el("Responses").hidden = id === "deepseek";
    show(""); updateBadge();
  }
  function readConfig() {
    const fail = (field, msg) => { setPanel(true); field.focus(); throw new Error(msg); };
    const base = url.value.trim();
    let dest;
    try { dest = new URL(base); } catch { fail(url, "请填写完整的 HTTPS 接口地址。"); }
    if (dest.protocol !== "https:" || dest.username || dest.password || /[?#\\\s]/.test(base)) {
      fail(url, "仅支持 HTTPS 接口，网址内不能有账号、密码或查询参数。");
    }
    if (!model.value.trim()) fail(model, "请填写服务商提供的模型名称。");
    if (!/^[!-~]+$/.test(key.value.trim())) fail(key, "请填写有效的 API Key，密钥中不能有空格。");
    return { provider: provider.value, base_url: base, model: model.value.trim(), api_key: key.value.trim(), api_style: style.value };
  }
  function snapshot() {
    if (!S.game || !S.roster.length) throw new Error("游戏资料尚未就绪，请检查本地数据。");
    const fields = readState(), summary = summarize(S, fields, activeCopies(), currentComp());
    if (!summary) throw new Error("还没有可分析的局面。请连接游戏、填写当前局面，或在「我的阵容」里选棋子。");
    const time = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    return { summary, time };
  }
  function closePreview() {
    preview = null;
    el("Preview").hidden = true;
    el("Summary").textContent = "";
    el("Peek").setAttribute("aria-expanded", "false");
    el("Peek").textContent = "预览发送内容";
    el("Ask").textContent = "获取云端推荐";
  }
  function refreshPreview() {
    try {
      preview = snapshot();
      el("Preview").hidden = false;
      el("Snapshot").textContent = "已锁定 " + preview.time + " 的局面";
      el("Summary").textContent = preview.summary;
      el("Peek").setAttribute("aria-expanded", "true");
      el("Peek").textContent = "取消预览";
      el("Ask").textContent = "分析预览局面";
      show("");
    } catch (e) { closePreview(); show(e.message, "error"); }
  }
  function clearAdvice() {
    el("Result").hidden = true;
    el("Text").textContent = el("Stamp").textContent = "";
  }
  function busy(v) {
    for (const id of ["Fields", "Ask", "Peek", "Refresh", "Setup"]) el(id).disabled = v;
    el("Card").setAttribute("aria-busy", String(v));
  }
  function resetCloud() {
    const old = active;
    active = null; old?.abort();
    busy(false); clearAdvice(); closePreview(); show("");
  }
  async function request(test) {
    if (active) return;
    let config, snap;
    try { config = readConfig(); if (!test) snap = preview || snapshot(); }
    catch (e) { show(e.message, "error"); return; }
    const ctl = active = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 42000);
    busy(true);
    if (!test) clearAdvice();
    show(test ? "正在测试连接…" : "正在分析 " + snap.time + " 的局面，本地推荐仍可用。");
    try {
      const response = await fetch(test ? "/api/cloud-test" : "/api/cloud-recommend", {
        method: "POST", headers: { "Content-Type": "application/json" }, mode: "same-origin", redirect: "error",
        cache: "no-store", credentials: "omit", signal: ctl.signal,
        body: JSON.stringify(test ? { config } : { config, state: { summary: snap.summary } }),
      });
      const data = await response.json().catch(() => null);
      if (active !== ctl) return;
      if (!response.ok || data?.ok !== true || (!test && !data.text?.trim?.())) {
        const msg = typeof data?.error === "string" ? data.error : "返回格式不正确，请检查接口和本地服务版本。";
        show(msg + " 本地推荐仍可用。", "error"); setPanel(true); return;
      }
      if (test) { show("连接成功，可以获取云端推荐。", "ok"); return; }
      closePreview(); setPanel(false); show("");
      el("Stamp").textContent = snap.time + " · " + config.model + " · 仅对应当时的局面";
      el("Text").textContent = data.text.trim();
      el("Result").hidden = false;
    } catch (e) {
      if (active === ctl) show((ctl.signal.aborted ? "请求超时。" : "本地助手未响应，请检查服务。") + " 本地推荐仍可用。", "error");
    } finally {
      clearTimeout(timer);
      if (active === ctl) { active = null; busy(false); }
    }
  }

  el("Setup").onclick = () => setPanel(el("Fields").hidden);
  el("Test").onclick = () => request(true);
  el("Ask").onclick = () => request(false);
  el("Peek").onclick = () => preview ? closePreview() : refreshPreview();
  el("Refresh").onclick = refreshPreview;
  el("Dismiss").onclick = clearAdvice;
  el("Forget").onclick = () => { key.value = ""; updateBadge(); show("已清除本页密钥。"); };
  provider.onchange = changeProvider;
  url.oninput = () => { const hadKey = !!key.value; key.value = ""; updateBadge(); show(hadKey ? "地址已变更，请重新输入密钥。" : ""); };
  for (const field of [key, model, style]) field.oninput = () => { updateBadge(); show(""); };
  el("Fields").addEventListener("paste", e => e.stopPropagation());
  document.addEventListener("jcc:new-game", resetCloud);
  window.addEventListener("pagehide", () => { resetCloud(); key.value = ""; updateBadge(); });
  provider.value = "openai";
  changeProvider();
})();
