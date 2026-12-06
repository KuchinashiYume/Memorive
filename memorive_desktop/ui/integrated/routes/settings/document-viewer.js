/* The settings category "Documents and external viewing" (data-panel="viewer"): the buttons that pick the folder
   a file choice opens in first and the one an export opens in first. The values themselves belong to the general
   settings record, which settings.js shows and collects.
   Uses the settings bridge (nativeAction, notify, markDirty; the window method is pick_settings_directory). Nothing
   else calls it. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-settings-preview');
  if (!root) return;
  const q = (selector) => root.querySelector(selector);
  const { nativeAction, notify: showToast, markDirty } = Memorive.settingsBridge;
  // What failed and why, each in the page's language, joined by that language's colon.
  const fail = (prefix) => (error) => showToast([prefix, error.message].map((text) => Memorive.app?.translate?.(text) || text)
    .join(Memorive.i18n.marks().colon));

  const pickDirectory = async (role, inputId) => {
    const receipt = await nativeAction('pick_settings_directory', role);
    if (receipt.status !== 'SELECTED') return receipt;
    q(`#${inputId}`).value = receipt.path;
    markDirty();
    showToast('目录已选择并通过本地访问检查；点击保存后持久化。');
    return receipt;
  };

  const actions = {
    'settings-workspace-browse': () => pickDirectory('workspace_root', 'settings-workspace-root').catch(fail('工作区选择失败')),
    'settings-artifact-browse': () => pickDirectory('artifact_root', 'settings-artifact-root').catch(fail('产物目录选择失败')),
  };
  document.addEventListener('click', (event) => {
    const target = event.target.closest('button');
    if (!target || !root.contains(target) || !actions[target.id]) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    void actions[target.id]();
  }, true);
})();
