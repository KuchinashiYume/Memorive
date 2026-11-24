/* The settings category "Documents and external viewing" (data-panel="viewer"): the buttons that pick the default
   workspace, the output folder and the external library's folder, the check of that library, and what follows from
   the library's kind. The values themselves belong to the general settings record, which settings.js shows and
   collects.
   Uses the settings bridge (nativeAction, notify, markDirty; the window methods are pick_settings_directory and
   test_external_library) and Memorive.settingsView. Nothing else calls it. */
(() => {
  'use strict';
  const root = document.getElementById('desktop-settings-preview');
  if (!root) return;
  const q = (selector) => root.querySelector(selector);
  const { nativeAction, notify: showToast, markDirty } = Memorive.settingsBridge;
  const fail = (prefix) => (error) => showToast(`${prefix}：${error.message}`);

  const pickDirectory = async (role, inputId) => {
    const receipt = await nativeAction('pick_settings_directory', role);
    if (receipt.status !== 'SELECTED') return receipt;
    q(`#${inputId}`).value = receipt.path;
    if (role === 'external_library' && !q('#settings-library-name').value.trim()) {
      q('#settings-library-name').value = receipt.path.split(/[\\/]/).filter(Boolean).at(-1) || '外部资料库';
    }
    markDirty();
    showToast('目录已选择并通过本地访问检查；点击保存后持久化。');
    return receipt;
  };

  const testLibrary = async () => {
    const providerKind = q('#settings-library-provider').value;
    const displayName = q('#settings-library-name').value.trim();
    const path = q('#settings-library-root').value.trim();
    if (providerKind === 'NONE') throw new Error('请先选择外部资料库类型。');
    if (!displayName) throw new Error('请填写“显示名称”；它只是在 Memorive 中显示的自定义标签。');
    if (!path) throw new Error(providerKind === 'OBSIDIAN'
      ? '请选择包含 .obsidian 文件夹的 Obsidian Vault 根目录。'
      : '请选择资料库根目录。');
    const button = q('#settings-library-test');
    button.disabled = true;
    button.textContent = '检测中…';
    q('#settings-library-dot').className = 'status-dot yellow';
    q('#settings-library-status').textContent = '正在检测';
    try {
      const receipt = await nativeAction('test_external_library', {
        provider_kind: providerKind,
        display_name: displayName,
        root: path
      });
      q('#settings-library-dot').className = 'status-dot green';
      q('#settings-library-status').textContent = '本地可用';
      q('#settings-library-copy').textContent = providerKind === 'OBSIDIAN'
        ? '目录可用，待保存'
        : '目录可用，待保存';
      showToast('目录可用');
      return receipt;
    } finally {
      button.disabled = false;
      button.textContent = '检测';
    }
  };

  q('#settings-library-provider').addEventListener('change', () => {
    const provider = q('#settings-library-provider').value;
    const configured = provider !== 'NONE';
    q('#settings-library-name').disabled = !configured;
    q('#settings-library-root').disabled = !configured;
    q('#settings-library-browse').disabled = !configured;
    q('#settings-library-test').disabled = !configured;
    if (configured && !q('#settings-library-name').value.trim()) {
      q('#settings-library-name').value = {
        OBSIDIAN: 'Obsidian Vault', LOGSEQ: 'Logseq Graph', ZOTERO: 'Zotero Library', CUSTOM: '外部资料库'
      }[provider] || '外部资料库';
    }
    q('#settings-library-root-help').textContent = {
      OBSIDIAN: '请选择包含 .obsidian 文件夹的 Vault 根目录。',
      LOGSEQ: '请选择包含 logseq 文件夹的 Graph 根目录。',
      ZOTERO: '请选择包含 zotero.sqlite 的 Zotero 数据目录。',
      CUSTOM: '请选择由外部程序实际管理的资料库根目录。'
    }[provider] || '选择资料库类型后，再选择对应根目录。';
    q('#settings-library-status').textContent = configured ? '待检测' : '未检测';
    q('#settings-library-copy').textContent = configured ? '请先完成真实本地检测，再保存设置' : '尚未配置';
    q('#settings-library-dot').className = 'status-dot yellow';
    Memorive.settingsView.setDirty();
  });

  const actions = {
    'settings-workspace-browse': () => pickDirectory('workspace_root', 'settings-workspace-root').catch(fail('工作区选择失败')),
    'settings-artifact-browse': () => pickDirectory('artifact_root', 'settings-artifact-root').catch(fail('产物目录选择失败')),
    'settings-library-browse': () => pickDirectory('external_library', 'settings-library-root').catch(fail('资料库目录选择失败')),
    'settings-library-test': () => testLibrary().catch(fail('资料库检测失败')),
  };
  document.addEventListener('click', (event) => {
    const target = event.target.closest('button');
    if (!target || !root.contains(target) || !actions[target.id]) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    void actions[target.id]();
  }, true);
})();
