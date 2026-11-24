window.memoLoadPreferences = function () {
  const doc = document, api = Zotero.MemoriveCompanion, t = api.t, get = id => doc.getElementById("memo-pref-" + id);
  for (const e of doc.querySelectorAll("[data-memo]")) e.textContent = t(e.getAttribute("data-memo"));
  const option = (value, text) => { const o = doc.createElementNS("http://www.w3.org/1999/xhtml", "option"); o.value = value; o.textContent = text; get("connection").append(o); };
  const program = () => { const found = api.installed(); get("found").textContent = t("settings.programHelp") + " " + (get("helper").value ? "" : found ? t("settings.found", { path: found }) : t("settings.notFound")); };
  option(api.pref("connection") || "", api.pref("connectionName") || t("settings.none"));
  for (const key of ["helper", "workspace"]) {
    get(key).value = api.pref(key) || "";
    get(key).addEventListener("change", () => { api.pref(key, get(key).value.trim()); program(); get("status").textContent = t("settings.saved"); });
  }
  let list = [];
  const read = async () => {
    list = await api.connections();
    const chosen = api.pref("connection");
    get("connection").replaceChildren();
    if (!list.some(c => c.id === chosen)) option(chosen || "", api.pref("connectionName") || t("settings.none"));
    for (const c of list) option(c.id, c.name + " \u00b7 " + c.project_name);
    get("connection").value = chosen || "";
    return list.length;
  };
  get("connection").addEventListener("change", () => { const c = list.find(x => x.id === get("connection").value); if (c) { api.choose(c); api.eachPanel(p => p.refresh()); get("status").textContent = t("settings.saved"); } });
  get("check").addEventListener("click", async () => { try { program(); get("status").textContent = t("settings.ok", { n: await read() }); } catch (e) { get("status").textContent = api.explain(e); } });
  program();
  read().catch(() => {});
};
