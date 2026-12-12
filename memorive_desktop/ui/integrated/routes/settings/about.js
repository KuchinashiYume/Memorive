/* The settings category "About and version" (data-panel="update"): the buttons that open the project page and the
   local web page, help, design and licence documents. The software update rows of the same panel are update.js.
   Uses the settings bridge (nativeAction, notify; the window methods are open_project_page and open_local_help) and
   Memorive.settingsText. Nothing else calls it. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-settings-preview');
  if (!root) return;
  const { nativeAction, notify: showToast } = Memorive.settingsBridge;

  const openProjectPage = () => nativeAction('open_project_page').catch((error) => showToast(`项目页打开失败：${error.message}`));
  const openLocalHelp = (kind) => nativeAction('open_local_help', kind, Memorive.settingsText.language()).catch(() => {
    showToast(Memorive.app?.translate?.('文档打开失败，请检查默认打开程序') || '文档打开失败，请检查默认打开程序');
  });

  document.addEventListener('click', (event) => {
    const target = event.target.closest('button');
    if (!target || !root.contains(target)) return;
    const project = target.id === 'settings-project-page' || target.hasAttribute('data-project-page');
    if (!project && !target.dataset.localHelp) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    void (project ? openProjectPage() : openLocalHelp(target.dataset.localHelp));
  }, true);
})();
