var Memorive;
async function startup({ id, version, rootURI }) {
  for (const file of ["strings.js", "bridge.js", "panel.js", "main.js"]) Services.scriptloader.loadSubScript(rootURI + file);
  await Memorive.init({ id, version, rootURI });
  await Zotero.PreferencePanes.register({ id: "memorive-connection-pane", label: "Memorive", image: rootURI + "icon.svg", pluginID: id, src: rootURI + "preferences.xhtml", scripts: [rootURI + "preferences.js"] });
  for (const window of Zotero.getMainWindows()) Memorive.addToWindow(window);
}
function onMainWindowLoad({ window }) { Memorive?.addToWindow(window); }
function onMainWindowUnload({ window }) { Memorive?.removeFromWindow(window); }
function shutdown() { Memorive?.shutdown(); Memorive = undefined; }
function install() {}
function uninstall() {}
