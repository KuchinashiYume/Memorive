/* The self-check's page script (steps_pages.py, pages_are_used): goes through the main window's pages as a person does
   and answers with what it found. The __NAMES__ are filled in with this run's values. */
(async () => {
  window.__Desktop_NATIVE_STAGE__ = 'bootstrap';
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const waitUntil = async (predicate, timeout = 12000) => {
    const started = Date.now();
    while (!predicate()) {
      if (Date.now() - started > timeout) throw new Error('UI_WAIT_TIMEOUT');
      await wait(80);
    }
  };
  const configureCustomApiEndpoint = () => {
    const protocol = document.querySelector('[data-desktop-route="settings"] #settings-api-protocol');
    const endpoint = document.querySelector('[data-desktop-route="settings"] #settings-api-base-url');
    protocol.value = 'OPENAI_COMPATIBLE';
    protocol.dispatchEvent(new Event('change', { bubbles: true }));
    endpoint.value = 'https://native-smoke.invalid/v1';
    endpoint.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const app = window.Memorive?.app;
  const rectRatio = (left, right) => {
    const a = left.getBoundingClientRect().width;
    const b = right.getBoundingClientRect().width;
    return a / (a + b);
  };
  const settingsPaneMetrics = (settingsRoot) => {
    const categoryWidth = settingsRoot.querySelector('.desktop-settings-categories').getBoundingClientRect().width;
    const primaryWidth = settingsRoot.querySelector('#settings-primary').getBoundingClientRect().width;
    return {
      category_width: categoryWidth,
      primary_width: primaryWidth,
      primary_ratio: primaryWidth / (categoryWidth + primaryWidth),
    };
  };
  const accessibleBackIcon = (button) => Boolean(
    button?.querySelector('svg.desktop-symbol path')?.getAttribute('d') === 'm15 6-6 6 6 6'
    && button.getAttribute('aria-label')
    && button.getBoundingClientRect().width >= 30
    && button.getBoundingClientRect().height >= 30
  );

  window.__Desktop_NATIVE_STAGE__ = 'home';
  app.activate('home');
  const homeRoot = document.querySelector('[data-desktop-route="inbox"] #desktop-inbox-preview');
  const home = {
    title: document.title,
    prompt: homeRoot.querySelector('#desktop-blank-state')?.textContent.trim(),
    selected_nav_count: document.querySelectorAll('#desktop-shell .desktop-nav-item[aria-current="page"]').length,
    back_hidden: homeRoot.querySelector('#desktop-return-main').hidden,
  };

  const routeRows = app.routes.map((route) => {
    const row = app.activate(route);
    return {
      route,
      active_surface_count: row.active_surface_count,
      selected_nav_count: row.selected_nav_count,
      content_shell_present: row.content_shell_present,
      placeholder_visible: row.placeholder_visible,
    };
  });

  window.__Desktop_NATIVE_STAGE__ = 'settings';
  app.activate('settings');
  const settingsRoot = document.querySelector('[data-desktop-route="settings"] #desktop-settings-preview');
  const settingsPrimaryInitiallyHidden = settingsRoot.querySelector('#settings-primary').hidden;
  const modeHiddenInDirectory = settingsRoot.querySelector('#settings-mode').hidden;
  settingsRoot.querySelector('[data-category="api"]').click();
  await waitUntil(() => settingsRoot.querySelector('#settings-primary').getBoundingClientRect().width >= 700);
  await wait(40);
  const modeVisibleInApi = !settingsRoot.querySelector('#settings-mode').hidden;
  const apiTwoPane = settingsPaneMetrics(settingsRoot);
  settingsRoot.querySelector('#settings-mode button[data-mode="normal"]').click();
  const emptyCard = settingsRoot.querySelector('#settings-api-empty');
  const emptyStrongRect = emptyCard.querySelector('strong').getBoundingClientRect();
  const emptyCopyRect = emptyCard.querySelector('.desktop-settings-api-empty-copy span').getBoundingClientRect();
  const emptyLayout = {
    visible: !emptyCard.hidden,
    heading_width: emptyStrongRect.width,
    copy_width: emptyCopyRect.width,
    non_overlapping: emptyStrongRect.bottom <= emptyCopyRect.top + 1,
  };
  const providerInput = settingsRoot.querySelector('#settings-provider');
  const orphanCreateReceipt = await window.Memorive?.settingsBridge.call('settings.credential_create', {
    provider: __CUSTOM_PROVIDER__,
    logical_key: 'primary',
    secret_input: __CUSTOM_CREDENTIAL__,
    expected_revision: window.Memorive?.settingsBridge.inspect().revision,
  });
  await window.Memorive?.settingsBridge.refresh();
  const orphanStateBeforeBinding = await window.Memorive?.settingsBridge.call('settings.get_state', {});
  settingsRoot.querySelector('#settings-add-api').click();
  await wait(220);
  const normalModelForm = {
    model_name_visible: getComputedStyle(settingsRoot.querySelector('#settings-model-name')).display !== 'none',
    plan_values: [...settingsRoot.querySelectorAll('#settings-model-plan [data-model-plan]')].map((node) => node.dataset.modelPlan),
    plan_labels: [...settingsRoot.querySelectorAll('#settings-model-plan [data-model-plan]')].map((node) => node.textContent.trim()),
    selected_plan: settingsRoot.querySelector('#settings-model-plan [aria-checked="true"]')?.dataset.modelPlan || null,
    thinking_is_switch: settingsRoot.querySelector('#settings-thinking-enabled')?.getAttribute('role') === 'switch',
    tier_input_hidden: getComputedStyle(settingsRoot.querySelector('#settings-model-tier').closest('label')).display === 'none',
    thinking_hidden: getComputedStyle(settingsRoot.querySelector('#settings-thinking-enabled').closest('.desktop-settings-thinking-row')).display === 'none',
    text_thinking_absent: !settingsRoot.querySelector('#settings-thinking-mode'),
  };
  const tierInteraction = [];
  for (const tierButton of settingsRoot.querySelectorAll('#settings-model-plan [data-model-plan]')) {
    tierButton.click();
    await wait(24);
    const selectedTier = settingsRoot.querySelector('#settings-model-plan [aria-checked="true"]');
    const unselectedTier = [...settingsRoot.querySelectorAll('#settings-model-plan [data-model-plan]')]
      .find((node) => node !== selectedTier);
    const selectedStyle = getComputedStyle(selectedTier);
    const unselectedStyle = getComputedStyle(unselectedTier);
    tierInteraction.push({
      requested: tierButton.dataset.modelPlan,
      selected: selectedTier?.dataset.modelPlan || null,
      selected_aria_checked: selectedTier?.getAttribute('aria-checked') || null,
      selected_box_shadow: selectedStyle.boxShadow,
      selected_background: selectedStyle.backgroundColor,
      unselected_background: unselectedStyle.backgroundColor,
      visual_difference: selectedStyle.backgroundColor !== unselectedStyle.backgroundColor
        || selectedStyle.boxShadow !== unselectedStyle.boxShadow,
      page_save_enabled: !settingsRoot.querySelector('#settings-save').disabled,
    });
  }
  normalModelForm.tier_interaction = tierInteraction;
  settingsRoot.querySelector('#settings-mode button[data-mode="advanced"]').click();
  const advancedTierLabel = settingsRoot.querySelector('#settings-model-tier').closest('label');
  const advancedTierRect = advancedTierLabel.getBoundingClientRect();
  const advancedTierStyle = getComputedStyle(advancedTierLabel);
  const advancedModelForm = {
    tier_visible: advancedTierStyle.display !== 'none',
    plan_hidden: getComputedStyle(settingsRoot.querySelector('#settings-model-plan')).display === 'none',
    thinking_is_same_switch: settingsRoot.querySelectorAll('#settings-thinking-enabled').length === 1,
    tier_label_width: advancedTierRect.width,
    tier_label_height: advancedTierRect.height,
    tier_label_white_space: advancedTierStyle.whiteSpace,
    tier_label_writing_mode: advancedTierStyle.writingMode,
  };
  providerInput.value = __CUSTOM_PROVIDER__;
  providerInput.dispatchEvent(new Event('input', { bubbles: true }));
  configureCustomApiEndpoint();
  settingsRoot.querySelector('#settings-api-key').value = __CUSTOM_CREDENTIAL__;
  settingsRoot.querySelector('#settings-model-name').value = 'sonnet5';
  settingsRoot.querySelector('#settings-model-tier').value = 'high-quality';
  settingsRoot.querySelector('#settings-model-plan [data-model-plan="HIGH_QUALITY"]').click();
  const thinkingControl = settingsRoot.querySelector('#settings-thinking-enabled');
  if (thinkingControl.getAttribute('aria-checked') !== 'true') thinkingControl.click();
  let credentialService = null;
  let credentialService2 = null;
  let credentialState = null;
  let settingsSaveReceipt = null;
  let mappedState = null;
  let mappingEvidence = null;
  let duplicateProviderEvidence = null;
  let currentTaskModelEvidence = null;
  let localReferenceEvidence = null;
  let orphanReferenceEvidence = null;
  let draftAfterSave = null;
  let modeHiddenInViewer = null;
  let modeVisibleInWorkflow = null;
  let workflowTwoPane = null;
  let workflowVisibleModes = null;
  let developerApiEvidence = null;
  let developerWorkflowEvidence = null;
  try {
    credentialService = await window.Memorive?.settingsBridge.bindCredential();
    credentialState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    if (!credentialService?.config_id) throw new Error('CONFIGURED_MODEL_SERVICE_MISSING');
    orphanReferenceEvidence = {
      created_ref: orphanCreateReceipt.credential_ref,
      reused_ref: credentialService.credential_ref,
      reused: orphanCreateReceipt.credential_ref === credentialService.credential_ref,
      service_count_before: orphanStateBeforeBinding.settings.model_services.length,
      provider_reference_count_before: orphanStateBeforeBinding.settings.credential_references
        .filter((row) => row.provider === __CUSTOM_PROVIDER__).length,
      provider_reference_count_after: credentialState.settings.credential_references
        .filter((row) => row.provider === __CUSTOM_PROVIDER__).length,
      provider_service_count_after: credentialState.settings.model_services
        .filter((row) => row.provider === __CUSTOM_PROVIDER__).length,
    };
    const serviceCard = settingsRoot.querySelector(`[data-config-id="${CSS.escape(credentialService.config_id)}"]`);
    const statusCard = serviceCard?.querySelector('.desktop-settings-status-card');
    localReferenceEvidence = {
      card_present: Boolean(serviceCard),
      model_card_heading: serviceCard?.querySelector('.desktop-settings-api-summary strong')?.textContent.trim() || null,
      heading: statusCard?.querySelector('strong')?.textContent.trim() || null,
      button_text: serviceCard?.querySelector('[data-credential-status]')?.textContent.trim() || null,
      neutral_class: statusCard?.classList.contains('neutral') || false,
      yellow_class: statusCard?.classList.contains('yellow') || false,
      background_color: statusCard ? getComputedStyle(statusCard).backgroundColor : null,
    };
    draftAfterSave = {
      provider: providerInput.value,
      api_key: settingsRoot.querySelector('#settings-api-key').value,
      model_name: settingsRoot.querySelector('#settings-model-name').value,
      tier: settingsRoot.querySelector('#settings-model-tier').value,
      thinking_enabled: settingsRoot.querySelector('#settings-thinking-enabled').getAttribute('aria-checked') === 'true',
      closed: settingsRoot.querySelector('#settings-api-draft').hidden,
    };

    settingsRoot.querySelector('#settings-add-api').click();
    await wait(160);
    providerInput.value = `  ${__CUSTOM_PROVIDER__}  `;
    providerInput.dispatchEvent(new Event('input', { bubbles: true }));
    configureCustomApiEndpoint();
    settingsRoot.querySelector('#settings-api-key').value = __CUSTOM_CREDENTIAL_2__;
    settingsRoot.querySelector('#settings-model-name').value = 'sonnet5';
    settingsRoot.querySelector('#settings-model-tier').value = 'high-quality';
    settingsRoot.querySelector('#settings-model-plan [data-model-plan="HIGH_QUALITY"]').click();
    if (settingsRoot.querySelector('#settings-thinking-enabled').getAttribute('aria-checked') !== 'true') {
      settingsRoot.querySelector('#settings-thinking-enabled').click();
    }
    const duplicateRevisionBefore = window.Memorive?.settingsBridge.inspect().revision;
    const duplicateCountBefore = credentialState.settings.model_services.length;
    const duplicateResult = await window.Memorive?.settingsBridge.bindCredential();
    const duplicateState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    const duplicateProviderStyle = getComputedStyle(providerInput);
    duplicateProviderEvidence = {
      result_is_null: duplicateResult === null,
      revision_unchanged: duplicateState.revision === duplicateRevisionBefore,
      service_count_unchanged: duplicateState.settings.model_services.length === duplicateCountBefore,
      invalid_class: providerInput.classList.contains('is-invalid'),
      aria_invalid: providerInput.getAttribute('aria-invalid'),
      status_copy: settingsRoot.querySelector('#settings-draft-status').textContent.trim(),
      red_border: duplicateProviderStyle.borderColor,
      red_background: duplicateProviderStyle.backgroundColor,
    };
    settingsRoot.querySelector('#settings-cancel-api').click();
    await wait(120);

    settingsRoot.querySelector('#settings-add-api').click();
    await wait(160);
    settingsRoot.querySelector('#settings-mode button[data-mode="normal"]').click();
    providerInput.value = __CUSTOM_PROVIDER_2__;
    providerInput.dispatchEvent(new Event('input', { bubbles: true }));
    configureCustomApiEndpoint();
    settingsRoot.querySelector('#settings-api-key').value = __CUSTOM_CREDENTIAL_2__;
    settingsRoot.querySelector('#settings-model-name').value = 'GPT5.6Luna';
    settingsRoot.querySelector('#settings-model-plan [data-model-plan="STANDARD"]').click();
    if (settingsRoot.querySelector('#settings-thinking-enabled').getAttribute('aria-checked') === 'true') {
      settingsRoot.querySelector('#settings-thinking-enabled').click();
    }
    credentialService2 = await window.Memorive?.settingsBridge.bindCredential();
    credentialState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    if (!credentialService2?.config_id) throw new Error('SECOND_CONFIGURED_MODEL_SERVICE_MISSING');

    const apiDeveloperButton = settingsRoot.querySelector('#settings-mode button[data-mode="developer"]');
    apiDeveloperButton.click();
    await waitUntil(() => (
      apiDeveloperButton.getAttribute('aria-pressed') === 'true'
      && getComputedStyle(settingsRoot.querySelector('#settings-api-code-workbench')).display !== 'none'
      && getComputedStyle(settingsRoot.querySelector('#settings-api-list')).display === 'none'
    ));
    const apiWorkbenchVisibleBeforeSave =
      getComputedStyle(settingsRoot.querySelector('#settings-api-code-workbench')).display !== 'none';
    const apiNormalListHiddenBeforeSave =
      getComputedStyle(settingsRoot.querySelector('#settings-api-list')).display === 'none';
    const apiEditor = settingsRoot.querySelector('#settings-api-code');
    const apiDocument = window.Memorive?.settingsBridge.developerDocument('api');
    const validationCode = (scope, value) => {
      try {
        window.Memorive?.settingsBridge.validateDeveloperDocument(scope, value);
        return null;
      } catch (error) {
        return error.code || String(error.message || error).split(':')[0];
      }
    };
    const apiSecretDocument = { ...apiDocument, token: 'must-remain-forbidden' };
    const apiUnknownDocument = { ...apiDocument, unsupported_field: true };
    const apiWriteDocument = structuredClone(apiDocument);
    apiWriteDocument.model_services[0].api_key = __CUSTOM_CREDENTIAL_2__;
    apiWriteDocument.model_services.push({
      config_id: 'developer-code-model',
      provider: __CUSTOM_PROVIDER_3__,
      credential_ref: '',
      model_name: 'DeveloperModel',
      api_protocol: 'OPENAI_COMPATIBLE',
      api_base_url: 'https://native-smoke.invalid/v1',
      tier: 'standard',
      thinking_mode: '',
      plan: 'STANDARD',
      api_key: __CUSTOM_CREDENTIAL_3__,
    });
    apiEditor.value = JSON.stringify(apiWriteDocument, null, 2) + '\n';
    apiEditor.dispatchEvent(new Event('input', { bubbles: true }));
    settingsRoot.querySelector('#settings-api-code-diff-toggle').click();
    await wait(40);
    const apiDiffRows = settingsRoot.querySelector('#settings-api-code-diff-rows');
    const apiAddedRow = apiDiffRows.querySelector('.desktop-settings-diff-added');
    const apiRemovedRow = apiDiffRows.querySelector('.desktop-settings-diff-removed');
    const apiVisualBeforeSave = {
      syntax_token_count: Number(settingsRoot.querySelector('#settings-api-code-highlight').dataset.tokenCount || 0),
      syntax_colour_count: new Set(
        [...settingsRoot.querySelectorAll('#settings-api-code-highlight [class^="desktop-settings-json-"]')]
          .map((node) => getComputedStyle(node).color)
      ).size,
      diff_added_count: Number(apiDiffRows.dataset.addedCount || 0),
      diff_removed_count: Number(apiDiffRows.dataset.removedCount || 0),
      added_background: apiAddedRow ? getComputedStyle(apiAddedRow).backgroundColor : null,
      removed_background: apiRemovedRow ? getComputedStyle(apiRemovedRow).backgroundColor : null,
      backgrounds_differ: Boolean(apiAddedRow && apiRemovedRow)
        && getComputedStyle(apiAddedRow).backgroundColor !== getComputedStyle(apiRemovedRow).backgroundColor,
    };
    const apiDeveloperRevisionBefore = window.Memorive?.settingsBridge.inspect().revision;
    const apiDeveloperReceipt = await window.Memorive?.settingsBridge.saveDeveloper('api');
    const apiDeveloperState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    const apiDeveloperInspect = window.Memorive?.settingsBridge.inspect().developer_editor;
    developerApiEvidence = {
      workbench_visible_before_save: apiWorkbenchVisibleBeforeSave,
      normal_list_hidden_before_save: apiNormalListHiddenBeforeSave,
      workbench_visible: getComputedStyle(settingsRoot.querySelector('#settings-api-code-workbench')).display !== 'none',
      normal_list_hidden: getComputedStyle(settingsRoot.querySelector('#settings-api-list')).display === 'none',
      schema_version: apiDocument.schema_version,
      secret_field_block: validationCode('api', apiSecretDocument),
      unknown_field_block: validationCode('api', apiUnknownDocument),
      credential_values_absent: !apiEditor.value.includes(__CUSTOM_CREDENTIAL__)
        && !apiEditor.value.includes(__CUSTOM_CREDENTIAL_2__),
      api_key_fields_present: window.Memorive?.settingsBridge.developerDocument('api').model_services
        .every((row) => Object.prototype.hasOwnProperty.call(row, 'api_key')),
      api_key_fields_empty_after_save: window.Memorive?.settingsBridge.developerDocument('api').model_services
        .every((row) => row.api_key === ''),
      credential_refs_only: apiDocument.model_services.every((row) => /^REF:windows:/.test(row.credential_ref)),
      line_number_count: settingsRoot.querySelector('#settings-api-code-lines').textContent.trim().split('\n').length,
      editor_line_count: apiEditor.value.split('\n').length,
      save_action: apiDeveloperReceipt.action,
      revision_increased: apiDeveloperState.revision > apiDeveloperRevisionBefore,
      persisted_service_count: apiDeveloperState.settings.model_services.length,
      developer_created_service_present: apiDeveloperState.settings.model_services
        .some((row) => row.provider === __CUSTOM_PROVIDER_3__),
      developer_created_credential_ref: apiDeveloperState.settings.model_services
        .find((row) => row.provider === __CUSTOM_PROVIDER_3__)?.credential_ref || null,
      status_copy: settingsRoot.querySelector('#settings-api-code-status').textContent.trim(),
      credential_write_count: apiDeveloperInspect.credential_write_count,
      api_key_scrub_count: apiDeveloperInspect.api_key_scrub_count,
      visual_before_save: apiVisualBeforeSave,
    };
    const developerCreatedReference = apiDeveloperState.settings.model_services
      .find((row) => row.provider === __CUSTOM_PROVIDER_3__)?.credential_ref;
    if (!developerCreatedReference) throw new Error('DEVELOPER_CREATED_REFERENCE_MISSING');
    await window.Memorive?.settingsBridge.call('settings.credential_delete', {
      credential_ref: developerCreatedReference,
      expected_revision: apiDeveloperState.revision,
    });
    await window.Memorive?.settingsBridge.refresh();
    credentialState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    developerApiEvidence.developer_created_service_removed_after_probe = credentialState.settings.model_services
      .every((row) => row.provider !== __CUSTOM_PROVIDER_3__);

    settingsRoot.querySelector('[data-category="viewer"]').click();
    await wait(260);
    modeHiddenInViewer = settingsRoot.querySelector('#settings-mode').hidden;
    settingsRoot.querySelector('[data-category="workflow"]').click();
    await wait(400);
    modeVisibleInWorkflow = !settingsRoot.querySelector('#settings-mode').hidden;
    workflowTwoPane = settingsPaneMetrics(settingsRoot);
    workflowVisibleModes = [...settingsRoot.querySelectorAll('#settings-mode button[data-mode]')]
      .filter((button) => !button.hidden)
      .map((button) => button.dataset.mode);
    settingsRoot.querySelector('#settings-font-size').textContent = '110%';
    settingsRoot.querySelector('#settings-full-tooltips').setAttribute('aria-checked', 'false');

    const configureWorkflowNode = async (step, profileRef) => {
      settingsRoot.querySelector(`button.desktop-settings-node[data-step="${step}"]`).click();
      await wait(180);
      settingsRoot.querySelector('#settings-adjust-model').click();
      await wait(80);
      const buttons = [...settingsRoot.querySelectorAll('#settings-model-menu button[data-profile-ref]')];
      const target = buttons.find((button) => button.dataset.profileRef === profileRef);
      if (!target || target.disabled) throw new Error(`CONFIGURED_MODEL_OPTION_UNAVAILABLE:${step}`);
      const options = buttons.map((button) => ({
        profile_ref: button.dataset.profileRef,
        model_key: button.dataset.modelKey || '',
        label: button.querySelector('span:nth-of-type(2)')?.textContent.trim() || '',
        note: button.querySelector('small')?.textContent.trim() || '',
        disabled: button.disabled,
      }));
      target.click();
      await wait(60);
      return { options, selected_profile_ref: profileRef };
    };

    const workflowNodes = {
      card: await configureWorkflowNode('card', credentialService.config_id),
      card_review: await configureWorkflowNode('card-review', credentialService2.config_id),
      analysis: await configureWorkflowNode('analysis', credentialService.config_id),
      judgment_review: await configureWorkflowNode('judgment-review', credentialService2.config_id),
    };
    const revisionBeforeWorkflowSave = window.Memorive?.settingsBridge.inspect().revision;
    const workflowPageSave = settingsRoot.querySelector('#settings-save');
    if (workflowPageSave.disabled) throw new Error('MAPPED_WORKFLOW_PAGE_SAVE_DISABLED');
    workflowPageSave.click();
    await waitUntil(() => {
      const inspect = window.Memorive?.settingsBridge.inspect();
      return inspect.revision > revisionBeforeWorkflowSave
        && inspect.last_mutation_receipt?.method === 'settings.save'
        && inspect.last_mutation_receipt?.action === 'SAVE';
    });
    settingsSaveReceipt = window.Memorive?.settingsBridge.inspect().last_mutation_receipt;
    mappedState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    const configuredIds = new Set(credentialState.settings.model_services.map((service) => service.config_id));
    mappingEvidence = {
      option_count: workflowNodes.analysis.options.length,
      enabled_count: workflowNodes.analysis.options.filter((option) => !option.disabled).length,
      configured_profile_present: workflowNodes.analysis.options.some((option) => option.profile_ref === credentialService.config_id),
      configured_option_label: workflowNodes.analysis.options.find((option) => option.profile_ref === credentialService.config_id)?.label || null,
      sample_option_count: workflowNodes.analysis.options.filter((option) => /sample|示例/i.test(option.label)).length,
      every_option_is_configured: Object.values(workflowNodes).every((node) => node.options.every((option) => configuredIds.has(option.profile_ref))),
      nodes: workflowNodes,
      mapped_profile_refs: Object.fromEntries(
        mappedState.settings.workflow.nodes
          .filter((row) => ['card_distill', 'transport_review', 'analysis', 'judgment_review'].includes(row.node_id))
          .map((row) => [row.node_id, row.profile_ref])
      ),
    };

    const workflowWorkarea = settingsRoot.querySelector('#settings-workarea');
    const workflowNodePanel = settingsRoot.querySelector('#settings-node-settings');
    const workflowDeveloperButton = settingsRoot.querySelector('#settings-mode button[data-mode="developer"]');
    const workflowWorkbench = settingsRoot.querySelector('#settings-workflow-code-workbench');
    const workflowFlow = settingsRoot.querySelector('.desktop-settings-flow');
    settingsRoot.querySelector('button.desktop-settings-node[data-step="analysis"]').click();
    await waitUntil(() => workflowWorkarea.classList.contains('has-node') && !workflowNodePanel.hidden);
    const workflowNodeOpenBeforeDeveloper = workflowWorkarea.classList.contains('has-node')
      && !workflowNodePanel.hidden;
    workflowDeveloperButton.click();
    await waitUntil(() => (
      workflowDeveloperButton.getAttribute('aria-pressed') === 'true'
      && !workflowWorkarea.classList.contains('has-node')
      && workflowNodePanel.hidden
      && workflowNodePanel.getAttribute('aria-hidden') === 'true'
      && getComputedStyle(workflowWorkbench).display !== 'none'
      && getComputedStyle(workflowFlow).display === 'none'
    ));
    const workflowNodeClosedBeforeDeveloper = !workflowWorkarea.classList.contains('has-node')
      && workflowNodePanel.hidden
      && workflowNodePanel.getAttribute('aria-hidden') === 'true';
    const workflowWorkbenchVisibleBeforeSave =
      getComputedStyle(settingsRoot.querySelector('#settings-workflow-code-workbench')).display !== 'none';
    const workflowFlowHiddenBeforeSave =
      getComputedStyle(settingsRoot.querySelector('.desktop-settings-flow')).display === 'none';
    const workflowEditor = settingsRoot.querySelector('#settings-workflow-code');
    const workflowDocument = window.Memorive?.settingsBridge.developerDocument('workflow');
    const workflowUnknownDocument = { ...workflowDocument, arbitrary_command: 'blocked' };
    const workflowWriteDocument = structuredClone(workflowDocument);
    const editableWorkflowNode = workflowWriteDocument.nodes.find((node) => node.node_id === 'transport_review');
    editableWorkflowNode.retry_count = editableWorkflowNode.retry_count === 3 ? 4 : 3;
    workflowEditor.value = JSON.stringify(workflowWriteDocument, null, 2) + '\n';
    workflowEditor.dispatchEvent(new Event('input', { bubbles: true }));
    settingsRoot.querySelector('#settings-workflow-code-diff-toggle').click();
    await wait(40);
    const workflowDiffRows = settingsRoot.querySelector('#settings-workflow-code-diff-rows');
    const workflowAddedRow = workflowDiffRows.querySelector('.desktop-settings-diff-added');
    const workflowRemovedRow = workflowDiffRows.querySelector('.desktop-settings-diff-removed');
    const workflowVisualBeforeSave = {
      syntax_token_count: Number(settingsRoot.querySelector('#settings-workflow-code-highlight').dataset.tokenCount || 0),
      syntax_colour_count: new Set(
        [...settingsRoot.querySelectorAll('#settings-workflow-code-highlight [class^="desktop-settings-json-"]')]
          .map((node) => getComputedStyle(node).color)
      ).size,
      diff_added_count: Number(workflowDiffRows.dataset.addedCount || 0),
      diff_removed_count: Number(workflowDiffRows.dataset.removedCount || 0),
      added_background: workflowAddedRow ? getComputedStyle(workflowAddedRow).backgroundColor : null,
      removed_background: workflowRemovedRow ? getComputedStyle(workflowRemovedRow).backgroundColor : null,
      backgrounds_differ: Boolean(workflowAddedRow && workflowRemovedRow)
        && getComputedStyle(workflowAddedRow).backgroundColor !== getComputedStyle(workflowRemovedRow).backgroundColor,
    };
    const workflowDeveloperRevisionBefore = window.Memorive?.settingsBridge.inspect().revision;
    const workflowDeveloperReceipt = await window.Memorive?.settingsBridge.saveDeveloper('workflow');
    const workflowDeveloperState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
    developerWorkflowEvidence = {
      tertiary_open_before_switch: workflowNodeOpenBeforeDeveloper,
      tertiary_closed_before_developer: workflowNodeClosedBeforeDeveloper,
      workbench_visible_before_save: workflowWorkbenchVisibleBeforeSave,
      flow_hidden_before_save: workflowFlowHiddenBeforeSave,
      workbench_visible: getComputedStyle(settingsRoot.querySelector('#settings-workflow-code-workbench')).display !== 'none',
      flow_hidden: getComputedStyle(settingsRoot.querySelector('.desktop-settings-flow')).display === 'none',
      schema_version: workflowDocument.schema_version,
      unknown_field_block: validationCode('workflow', workflowUnknownDocument),
      node_set_preserved: workflowDeveloperState.settings.workflow.nodes.length === workflowDocument.nodes.length,
      line_number_count: settingsRoot.querySelector('#settings-workflow-code-lines').textContent.trim().split('\n').length,
      editor_line_count: workflowEditor.value.split('\n').length,
      save_action: workflowDeveloperReceipt.action,
      revision_increased: workflowDeveloperState.revision > workflowDeveloperRevisionBefore,
      status_copy: settingsRoot.querySelector('#settings-workflow-code-status').textContent.trim(),
      visual_before_save: workflowVisualBeforeSave,
    };
    settingsRoot.querySelector('#settings-mode button[data-mode="normal"]').click();
    await wait(40);

    app.activate('current-task');
    await wait(220);
    const currentTaskRoot = document.querySelector('[data-desktop-route="current-task"] #desktop-tasks-preview');
    currentTaskRoot.querySelector('.desktop-tasks-task[data-run="run-042"]').click();
    await wait(180);
    const chooseTaskModel = async (step, profileRef) => {
      const node = currentTaskRoot.querySelector(`.desktop-tasks-node[data-step="${step}"]`);
      node.click();
      await wait(100);
      const replaceButton = currentTaskRoot.querySelector('#tasks-adjust-model');
      if (replaceButton.hidden || replaceButton.disabled) throw new Error(`TASK_MODEL_REPLACE_UNAVAILABLE:${step}`);
      replaceButton.click();
      await wait(60);
      const options = [...currentTaskRoot.querySelectorAll('#tasks-model-menu button[data-profile-ref]')].map((button) => ({
        profile_ref: button.dataset.profileRef,
        model_key: button.dataset.modelKey || '',
        model: button.dataset.model,
        disabled: button.disabled,
        note: button.querySelector('small')?.textContent.trim() || '',
      }));
      const target = currentTaskRoot.querySelector(`#tasks-model-menu button[data-profile-ref="${CSS.escape(profileRef)}"]`);
      if (!target || target.disabled) throw new Error(`TASK_CONFIGURED_MODEL_OPTION_UNAVAILABLE:${step}`);
      const selectedModel = target.dataset.model;
      target.click();
      await waitUntil(() => {
        const refreshedNode = currentTaskRoot.querySelector(`.desktop-tasks-node[data-step="${step}"]`);
        const saveStatus = currentTaskRoot.querySelector('#tasks-adjust-status');
        return refreshedNode?.dataset.profileRef === profileRef
          && refreshedNode?.dataset.model === selectedModel
          && saveStatus?.dataset.tone === 'success';
      });
      const refreshedNode = currentTaskRoot.querySelector(`.desktop-tasks-node[data-step="${step}"]`);
      return {
        options,
        selected_profile_ref: refreshedNode.dataset.profileRef,
        selected_model: refreshedNode.dataset.model,
        current_model_copy: currentTaskRoot.querySelector('#tasks-current-model').textContent.trim(),
      };
    };
    const taskCard = await chooseTaskModel('card', credentialService2.config_id);
    const taskAnalysis = await chooseTaskModel('analysis', credentialService.config_id);
    currentTaskModelEvidence = {
      tasks: window.Memorive?.tasksView.inspect(),
      card: taskCard,
      analysis: taskAnalysis,
    };
    app.activate('settings');
    await wait(100);
  } finally {
    for (const provider of [__CUSTOM_PROVIDER__, __CUSTOM_PROVIDER_2__, __CUSTOM_PROVIDER_3__]) {
      const cleanupState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
      const cleanupReference = cleanupState.settings.credential_references.find((row) => row.provider === provider)?.credential_ref;
      if (!cleanupReference) continue;
      await window.Memorive?.settingsBridge.call('settings.credential_delete', {
        credential_ref: cleanupReference,
        expected_revision: cleanupState.revision,
      });
      await window.Memorive?.settingsBridge.refresh();
    }
  }
  let settingsSavedState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
  if (mappingEvidence) {
    mappingEvidence.cleanup_profile_ref = settingsSavedState.settings.workflow.nodes.find((row) => row.node_id === 'analysis')?.profile_ref || null;
    mappingEvidence.cleanup_profile_refs = Object.fromEntries(
      settingsSavedState.settings.workflow.nodes
        .filter((row) => ['card_distill', 'transport_review', 'analysis', 'judgment_review'].includes(row.node_id))
        .map((row) => [row.node_id, row.profile_ref])
    );
  }
  window.__Desktop_NATIVE_STAGE__ = 'settings-viewer-directories';
  settingsRoot.querySelector('[data-category="viewer"]').click();
  await waitUntil(() => {
    const primaryWidth = settingsRoot.querySelector('#settings-primary').getBoundingClientRect().width;
    const nodeClosed = !settingsRoot.querySelector('.desktop-settings-workarea').classList.contains('has-node');
    const tertiaryClosed = settingsRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'true';
    return !settingsRoot.querySelector('[data-panel="viewer"]').hidden
      && nodeClosed && tertiaryClosed && primaryWidth >= 700;
  });
  const workspaceInput = settingsRoot.querySelector('#settings-workspace-root');
  const artifactInput = settingsRoot.querySelector('#settings-artifact-root');
  const libraryProvider = settingsRoot.querySelector('#settings-library-provider');
  await window.Memorive?.settingsBridge.call('settings.register_directory', {
    role: 'workspace_root', path: __WORKSPACE_ROOT__
  });
  await window.Memorive?.settingsBridge.call('settings.register_directory', {
    role: 'artifact_root', path: __ARTIFACT_ROOT__
  });
  workspaceInput.value = __WORKSPACE_ROOT__;
  workspaceInput.dispatchEvent(new Event('change', { bubbles: true }));
  artifactInput.value = __ARTIFACT_ROOT__;
  artifactInput.dispatchEvent(new Event('change', { bubbles: true }));
  libraryProvider.value = 'OBSIDIAN';
  libraryProvider.dispatchEvent(new Event('change', { bubbles: true }));
  settingsRoot.querySelector('#settings-library-name').value = '研究资料库';
  settingsRoot.querySelector('#settings-library-name').dispatchEvent(new Event('change', { bubbles: true }));
  settingsRoot.querySelector('#settings-library-root').value = __OBSIDIAN_ROOT__;
  settingsRoot.querySelector('#settings-library-root').dispatchEvent(new Event('change', { bubbles: true }));
  settingsRoot.querySelector('#settings-library-test').click();
  await waitUntil(() => (
    settingsRoot.querySelector('#settings-library-status').textContent.trim() === '本地可用'
    && !settingsRoot.querySelector('#settings-library-test').disabled
  ));
  const viewerRevisionBeforeSave = window.Memorive?.settingsBridge.inspect().revision;
  if (settingsRoot.querySelector('#settings-save').disabled) throw new Error('VIEWER_SETTINGS_SAVE_DISABLED');
  settingsRoot.querySelector('#settings-save').click();
  await waitUntil(() => (
    window.Memorive?.settingsBridge.inspect().revision > viewerRevisionBeforeSave
  ));
  settingsSavedState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
  settingsRoot.querySelector('#settings-library-test').click();
  await waitUntil(() => (
    settingsRoot.querySelector('#settings-library-status').textContent.trim() === '本地可用'
    && !settingsRoot.querySelector('#settings-library-test').disabled
  ));
  const externalLibraryEvidence = {
    provider_kind: settingsSavedState.settings.directories.external_library.provider_kind,
    enabled: settingsSavedState.settings.directories.external_library.enabled,
    display_name: settingsSavedState.settings.directories.external_library.display_name,
    root: settingsSavedState.settings.directories.external_library.root,
    workspace_root: settingsSavedState.settings.directories.workspace_root,
    artifact_root: settingsSavedState.settings.directories.artifact_root,
    external_refresh: settingsSavedState.settings.preferences.external_refresh,
    status_copy: settingsRoot.querySelector('#settings-library-status').textContent.trim(),
    detail_copy: settingsRoot.querySelector('#settings-library-copy').textContent.trim(),
    display_name_help_absent: !settingsRoot.querySelector('#settings-library-name').closest('label').querySelector('small'),
    display_name_placeholder: settingsRoot.querySelector('#settings-library-name').placeholder,
    root_help: settingsRoot.querySelector('#settings-library-root-help').textContent.trim(),
    alignment: (() => {
      const display = settingsRoot.querySelector('#settings-library-name').getBoundingClientRect();
      const rootInput = settingsRoot.querySelector('#settings-library-root').getBoundingClientRect();
      const rootHelp = settingsRoot.querySelector('#settings-library-root-help').getBoundingClientRect();
      return {
        input_top_delta: Math.abs(display.top - rootInput.top),
        input_height_delta: Math.abs(display.height - rootInput.height),
        root_help_below_input: rootHelp.top >= rootInput.bottom - 1,
        display_input_height: display.height,
        root_input_height: rootInput.height,
      };
    })(),
  };

  window.__Desktop_NATIVE_STAGE__ = 'settings-notifications';
  settingsRoot.querySelector('[data-category="notice"]').click();
  await wait(260);
  const errorSwitch = settingsRoot.querySelector('#settings-notify-error');
  const errorBefore = errorSwitch.getAttribute('aria-checked');
  errorSwitch.click();
  const errorOff = errorSwitch.getAttribute('aria-checked');
  errorSwitch.click();
  const errorOnAgain = errorSwitch.getAttribute('aria-checked');
  const soundSwitch = settingsRoot.querySelector('#settings-notify-sound');
  if (soundSwitch.getAttribute('aria-checked') !== 'true') soundSwitch.click();
  settingsRoot.querySelector('#settings-dnd-start').value = '00:00';
  settingsRoot.querySelector('#settings-dnd-start').dispatchEvent(new Event('change', { bubbles: true }));
  settingsRoot.querySelector('#settings-dnd-end').value = '00:00';
  settingsRoot.querySelector('#settings-dnd-end').dispatchEvent(new Event('change', { bubbles: true }));
  const notificationRevisionBeforeSave = window.Memorive?.settingsBridge.inspect().revision;
  if (settingsRoot.querySelector('#settings-save').disabled) throw new Error('NOTIFICATION_SETTINGS_SAVE_DISABLED');
  settingsRoot.querySelector('#settings-save').click();
  await waitUntil(() => (
    window.Memorive?.settingsBridge.inspect().revision > notificationRevisionBeforeSave
  ));
  settingsSavedState = await window.Memorive?.settingsBridge.call('settings.get_state', {});
  const notificationReceipt = await window.pywebview.api.test_windows_notification({ kind: 'COMPLETE' });
  const notificationEvidence = {
    error_toggle_cycle: { before: errorBefore, off: errorOff, on_again: errorOnAgain },
    persisted: {
      notifications_enabled: settingsSavedState.settings.preferences.notifications_enabled,
      task_complete_notification: settingsSavedState.settings.preferences.task_complete_notification,
      task_error_notification: settingsSavedState.settings.preferences.task_error_notification,
      approval_notification: settingsSavedState.settings.preferences.approval_notification,
      weekly_report_notification: settingsSavedState.settings.preferences.weekly_report_notification,
      notification_sound: settingsSavedState.settings.preferences.notification_sound,
      do_not_disturb_start: settingsSavedState.settings.preferences.do_not_disturb_start,
      do_not_disturb_end: settingsSavedState.settings.preferences.do_not_disturb_end,
      notification_open_task: settingsSavedState.settings.preferences.notification_open_task,
    },
    receipt: notificationReceipt,
  };
  window.__Desktop_NATIVE_STAGE__ = 'settings-workflow-layout';
  settingsRoot.querySelector('[data-category="workflow"]').click();
  await waitUntil(() => (
    !settingsRoot.querySelector('[data-panel="workflow"]').hidden
    && !settingsRoot.querySelector('.desktop-settings-workarea').classList.contains('has-node')
    && settingsRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'true'
    && settingsRoot.querySelector('#settings-primary').getBoundingClientRect().width >= 700
  ));
  settingsRoot.querySelector('#settings-mode button[data-mode="normal"]').click();
  await wait(40);
  const settingsWorkspace = settingsRoot.querySelector('.desktop-settings-workarea');
  const initialCategoryContainer = settingsRoot.querySelector('.desktop-settings-categories');
  const initialSelectedCategory = settingsRoot.querySelector('.desktop-settings-category[aria-selected="true"]');
  const initialCategoryIcon = initialSelectedCategory.querySelector('.desktop-settings-cat-icon');
  const initialCategoryContainerStyle = getComputedStyle(initialCategoryContainer);
  const initialSelectedCategoryStyle = getComputedStyle(initialSelectedCategory);
  const initialCategoryGeometry = {
    row_height: initialSelectedCategory.getBoundingClientRect().height,
    container_padding_left: Number.parseFloat(initialCategoryContainerStyle.paddingLeft),
    container_padding_right: Number.parseFloat(initialCategoryContainerStyle.paddingRight),
    card_padding_left: Number.parseFloat(initialSelectedCategoryStyle.paddingLeft),
    card_padding_right: Number.parseFloat(initialSelectedCategoryStyle.paddingRight),
    icon_width: initialCategoryIcon.getBoundingClientRect().width,
    icon_height: initialCategoryIcon.getBoundingClientRect().height,
  };
  const categoryRowGeometry = () => Array.from(
    settingsRoot.querySelectorAll('.desktop-settings-category')
  ).map((row) => {
    const card = row.getBoundingClientRect();
    const icon = row.querySelector('.desktop-settings-cat-icon').getBoundingClientRect();
    return {
      height: card.height,
      icon_center_x_delta: Math.abs((icon.left + icon.right - card.left - card.right) / 2),
      icon_center_y_delta: Math.abs((icon.top + icon.bottom - card.top - card.bottom) / 2),
    };
  });
  window.__Desktop_NATIVE_STAGE__ = 'settings-node-layout';
  settingsRoot.querySelector('button.desktop-settings-node[data-step="analysis"]').click();
  await waitUntil(() => (
    settingsWorkspace.classList.contains('has-node')
    && settingsRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'false'
    && settingsRoot.querySelector('#desktop-right-panel').getBoundingClientRect().width >= 479
    && settingsRoot.querySelector('#settings-resize-primary').hidden
    && categoryRowGeometry().every((row) => (
      Math.abs(row.height - initialCategoryGeometry.row_height) <= 0.5
      && row.icon_center_x_delta <= 0.5 && row.icon_center_y_delta <= 0.5
    ))
  ));
  const settingsShell = document.querySelector('#desktop-shell .desktop-workspace');
  const flowStageRect = settingsRoot.querySelector('#settings-flow-stage').getBoundingClientRect();
  const flowListRect = settingsRoot.querySelector('#settings-flow-list').getBoundingClientRect();
  const nodePrimaryRect = settingsRoot.querySelector('#settings-primary').getBoundingClientRect();
  const nodeCategoryRect = settingsRoot.querySelector('.desktop-settings-categories').getBoundingClientRect();
  const nodeRightRect = settingsRoot.querySelector('#desktop-right-panel').getBoundingClientRect();
  const selectedCategory = settingsRoot.querySelector('.desktop-settings-category[aria-selected="true"]');
  const selectedCategoryRect = selectedCategory.getBoundingClientRect();
  const selectedCategoryStyle = getComputedStyle(selectedCategory);
  const nodeCategoryContainerStyle = getComputedStyle(settingsRoot.querySelector('.desktop-settings-categories'));
  const nodeCategoryIcon = selectedCategory.querySelector('.desktop-settings-cat-icon');
  const selectedNav = document.querySelector('#desktop-shell .desktop-nav-item[aria-current="page"]');
  const selectedNavStyle = getComputedStyle(selectedNav);
  const modelHeading = settingsRoot.querySelector('.desktop-settings-model-heading');
  const modelDescription = settingsRoot.querySelector('.desktop-settings-model-description');
  const modelChoice = settingsRoot.querySelector('.desktop-settings-model-choice');
  const currentModel = settingsRoot.querySelector('#settings-current-model');
  const adjustModel = settingsRoot.querySelector('#settings-adjust-model');
  const originalModelCopy = currentModel.textContent;
  currentModel.textContent = 'GPT5.6Luna-standard-with-complete-model-name';
  currentModel.title = currentModel.textContent;
  await wait(24);
  const modelHeadingRect = modelHeading.getBoundingClientRect();
  const modelDescriptionRect = modelDescription.getBoundingClientRect();
  const modelChoiceRect = modelChoice.getBoundingClientRect();
  const currentModelRect = currentModel.getBoundingClientRect();
  const adjustModelRect = adjustModel.getBoundingClientRect();
  const currentModelStyle = getComputedStyle(currentModel);
  const adjustModelStyle = getComputedStyle(adjustModel);
  const nodeLayout = {
    category_rows: categoryRowGeometry(),
    category_width: nodeCategoryRect.width,
    category_inner_width: selectedCategoryRect.width,
    category_left_gutter: selectedCategoryRect.left - nodeCategoryRect.left,
    category_right_gutter: nodeCategoryRect.right - selectedCategoryRect.right,
    geometry_matches_initial: {
      container_padding_left: Number.parseFloat(nodeCategoryContainerStyle.paddingLeft),
      container_padding_right: Number.parseFloat(nodeCategoryContainerStyle.paddingRight),
      card_padding_left: Number.parseFloat(selectedCategoryStyle.paddingLeft),
      card_padding_right: Number.parseFloat(selectedCategoryStyle.paddingRight),
      icon_width: nodeCategoryIcon.getBoundingClientRect().width,
      icon_height: nodeCategoryIcon.getBoundingClientRect().height,
      initial: initialCategoryGeometry,
    },
    primary_width: nodePrimaryRect.width,
    tertiary_width: nodeRightRect.width,
    primary_resizer_hidden: settingsRoot.querySelector('#settings-resize-primary').hidden,
    flow_center_delta: Math.abs(
      (flowStageRect.left + flowStageRect.width / 2)
      - (nodePrimaryRect.left + settingsRoot.querySelector('#settings-primary').clientWidth / 2)
    ),
    node_open: settingsWorkspace.classList.contains('has-node'),
    model_layout: {
      description_hidden: getComputedStyle(modelDescription).display === 'none',
      description_empty: modelDescription.textContent.trim() === '',
      heading_before_choice: modelHeadingRect.bottom <= modelChoiceRect.top + 2,
      name_inside_choice: currentModelRect.top >= modelChoiceRect.top - 1
        && currentModelRect.bottom <= modelChoiceRect.bottom + 1,
      full_name: currentModel.textContent,
      full_name_visible: currentModel.scrollWidth <= currentModel.clientWidth + 1,
      model_white_space: currentModelStyle.whiteSpace,
      model_overflow_wrap: currentModelStyle.overflowWrap,
      adjust_width: adjustModelRect.width,
      adjust_text: adjustModel.textContent.trim(),
      adjust_white_space: adjustModelStyle.whiteSpace,
    },
    selected_treatment: {
      background_matches_nav: selectedCategoryStyle.backgroundColor === selectedNavStyle.backgroundColor,
      text_matches_nav: selectedCategoryStyle.color === selectedNavStyle.color,
      category_font_weight: selectedCategoryStyle.fontWeight,
      nav_font_weight: selectedNavStyle.fontWeight,
    },
  };
  currentModel.textContent = originalModelCopy;
  currentModel.title = originalModelCopy;
  const apiCategoryButton = settingsRoot.querySelector('[data-category="api"]');
  apiCategoryButton.click();
  await wait(420);
  const apiCategorySettled = () => (
    !settingsWorkspace.classList.contains('has-node')
    && settingsRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'true'
    && Math.abs(settingsPaneMetrics(settingsRoot).category_width - apiTwoPane.category_width) <= 1
  );
  if (!apiCategorySettled()) {
    // A same-category click is explicitly idempotent and closes a
    // stale tertiary inspector without replaying the whole transition.
    apiCategoryButton.click();
  }
  await waitUntil(() => (
    apiCategorySettled()
  ));
  const afterNodeCategoryLayout = {
    ...settingsPaneMetrics(settingsRoot),
    node_open: settingsWorkspace.classList.contains('has-node'),
    tertiary_hidden: settingsRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'true',
    primary_resizer_visible: !settingsRoot.querySelector('#settings-resize-primary').hidden,
  };
  const toast = settingsRoot.querySelector('#settings-toast');
  const toastCopy = toast.querySelector('span');
  toastCopy.textContent = '凭据安全保存失败：SETTINGS_CALL_FAILED:settings.credential_create:PARAMETER_INVALID:'
    + '输入字段校验失败，需要完整显示。'.repeat(24);
  toast.hidden = false;
  await wait(24);
  const toastRect = toast.getBoundingClientRect();
  const toastHostRect = document.getElementById('desktop-window').getBoundingClientRect();
  const toastCopyStyle = getComputedStyle(toastCopy);
  const longToast = {
    within_window: toastRect.left >= toastHostRect.left - 1 && toastRect.right <= toastHostRect.right + 1,
    text_fits_width: toastCopy.scrollWidth <= toastCopy.clientWidth + 1,
    wraps_to_multiple_lines: toastCopy.getBoundingClientRect().height
      > Number.parseFloat(toastCopyStyle.lineHeight) * 1.5,
    overflow_wrap: toastCopyStyle.overflowWrap,
  };
  toast.hidden = true;
  const networkFlagEvidence = window.Memorive?.settingsBridge.renderNetworkLocation({
    country_code: 'JP', colo: 'NRT'
  });
  const networkFlagNode = settingsRoot.querySelector('#settings-egress-location .desktop-settings-country-flag');
  networkFlagEvidence.country_text = settingsRoot.querySelector('#settings-egress-location').textContent.trim();
  networkFlagEvidence.role = networkFlagNode?.getAttribute('role') || null;
  networkFlagEvidence.graphic_child_count = networkFlagNode?.querySelector('svg')?.childElementCount || 0;
  const settingsBack = settingsRoot.querySelector('#desktop-return-main');
  const settings = {
    category_count: settingsRoot.querySelectorAll('.desktop-settings-category').length,
    primary_initially_hidden: settingsPrimaryInitiallyHidden,
    primary_size_css: getComputedStyle(settingsWorkspace).getPropertyValue('--desktop-settings-primary-size').trim(),
    tertiary_size_css: getComputedStyle(settingsShell).getPropertyValue('--desktop-right-size').trim(),
    api_two_pane: apiTwoPane,
    workflow_two_pane: workflowTwoPane,
    node_layout: nodeLayout,
    after_node_category_layout: afterNodeCategoryLayout,
    long_toast: longToast,
    flow_stage_width: flowStageRect.width,
    flow_list_width: flowListRect.width,
    preference_count: Object.keys(window.Memorive?.settingsBridge.collectSettings().preferences).length,
    provider_control_tag: providerInput.tagName,
    provider_control_type: providerInput.type,
    custom_provider: credentialService?.provider || null,
    custom_credential_ref: credentialService?.credential_ref || null,
    second_provider: credentialService2?.provider || null,
    second_credential_ref: credentialService2?.credential_ref || null,
    custom_provider_persisted: credentialState?.settings?.model_services?.some((row) => row.provider === __CUSTOM_PROVIDER__) || false,
    second_provider_persisted: credentialState?.settings?.model_services?.some((row) => row.provider === __CUSTOM_PROVIDER_2__) || false,
    persisted_model_profile: credentialState?.settings?.model_services?.find((row) => row.config_id === credentialService?.config_id) || null,
    persisted_second_model_profile: credentialState?.settings?.model_services?.find((row) => row.config_id === credentialService2?.config_id) || null,
    duplicate_provider: duplicateProviderEvidence,
    credential_cleaned: settingsSavedState.settings.credential_references.every((row) => ![__CUSTOM_PROVIDER__, __CUSTOM_PROVIDER_2__].includes(row.provider)),
    model_service_cleaned: settingsSavedState.settings.model_services.every((row) => ![__CUSTOM_PROVIDER__, __CUSTOM_PROVIDER_2__].includes(row.provider)),
    empty_layout: emptyLayout,
    normal_model_form: normalModelForm,
    advanced_model_form: advancedModelForm,
    developer_modes: {
      api: developerApiEvidence,
      workflow: developerWorkflowEvidence,
    },
    network_flag: networkFlagEvidence,
    empty_visible_after_cleanup: !settingsRoot.querySelector('#settings-api-empty').hidden,
    draft_after_save: draftAfterSave,
    local_reference: localReferenceEvidence,
    orphan_reference: orphanReferenceEvidence,
    mapping: mappingEvidence,
    current_task_models: currentTaskModelEvidence,
    external_library: externalLibraryEvidence,
    notification: notificationEvidence,
    mode_scope: {
      hidden_in_directory: modeHiddenInDirectory,
      visible_in_api: modeVisibleInApi,
      hidden_in_viewer: modeHiddenInViewer,
      visible_in_workflow: modeVisibleInWorkflow,
      workflow_visible_modes: workflowVisibleModes,
    },
    save_action: settingsSaveReceipt?.action || null,
    saved_font_scale: settingsSavedState.settings.preferences.font_scale_percent,
    saved_full_tooltips: settingsSavedState.settings.preferences.show_full_tooltips,
    back_text: settingsBack.textContent.trim(),
    back_control: accessibleBackIcon(settingsBack),
    back_gap: getComputedStyle(settingsBack.parentElement).gap,
    back_transform: getComputedStyle(settingsBack).transform,
  };

  window.__Desktop_NATIVE_STAGE__ = 'messages';
  app.activate('messages');
  const messagesRoot = document.querySelector('[data-desktop-route="messages"] #desktop-messages-preview');
  const visibleMessageCopy = [...messagesRoot.querySelectorAll('.desktop-messages-card .desktop-messages-copy')]
    .find((copy) => !copy.closest('.desktop-messages-card').hidden);
  if (!visibleMessageCopy) throw new Error('VISIBLE_MESSAGE_CARD_MISSING');
  visibleMessageCopy.click();
  await waitUntil(() => messagesRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'false');
  const messages = {
    detail_open: messagesRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'false',
    empty_visible: !messagesRoot.querySelector('#messages-empty').hidden,
    card_count: messagesRoot.querySelectorAll('.desktop-messages-card').length,
    close_text: messagesRoot.querySelector('#messages-close').textContent.trim(),
    close_control: accessibleBackIcon(messagesRoot.querySelector('#messages-close')),
    close_is_left_of_title: messagesRoot.querySelector('.desktop-messages-inspector-heading').firstElementChild?.id === 'messages-close',
    duplicate_close_count: messagesRoot.querySelectorAll('#messages-close').length,
  };

  window.__Desktop_NATIVE_STAGE__ = 'sessions';
  app.activate('sessions');
  const sessionsRoot = document.querySelector('[data-desktop-route="sessions"] #desktop-sessions-preview');
  const searchToggle = sessionsRoot.querySelector('#sessions-search-toggle');
  const search = sessionsRoot.querySelector('#sessions-search');
  sessionsRoot.querySelector('#sessions-search-toggle').click();
  search.value = 'Codex';
  search.dispatchEvent(new Event('input', { bubbles: true }));
  sessionsRoot.querySelector('#sessions-search-clear').click();
  await wait(80);
  const searchClosed = {
    hidden: sessionsRoot.querySelector('#sessions-searchbox').hidden,
    value: search.value,
    aria_expanded: searchToggle.getAttribute('aria-expanded'),
    focus_returned: document.activeElement === searchToggle,
  };
  sessionsRoot.querySelector('.desktop-sessions-card')?.click();
  await waitUntil(() => sessionsRoot.querySelectorAll('#sessions-turns .desktop-sessions-turn').length > 0);
  await waitUntil(() => {
    const ratio = rectRatio(sessionsRoot.querySelector('#sessions-listpane'), sessionsRoot.querySelector('#sessions-detail'));
    return sessionsRoot.querySelector('#sessions-detail').getAttribute('aria-hidden') === 'false'
      && ratio >= 0.38 && ratio <= 0.42;
  });
  const sessionStageRect = sessionsRoot.querySelector('#sessions-stage').getBoundingClientRect();
  const sessionListRect = sessionsRoot.querySelector('#sessions-listpane').getBoundingClientRect();
  const sessions = {
    search_closed: searchClosed,
    close_text: sessionsRoot.querySelector('#sessions-close').textContent.trim(),
    close_control: accessibleBackIcon(sessionsRoot.querySelector('#sessions-close')),
    list_ratio: rectRatio(sessionsRoot.querySelector('#sessions-listpane'), sessionsRoot.querySelector('#sessions-detail')),
    duplicate_close_count: sessionsRoot.querySelectorAll('#sessions-close').length,
    real_card_count: sessionsRoot.querySelectorAll('.desktop-sessions-card').length,
    rendered_turn_count: sessionsRoot.querySelectorAll('#sessions-turns .desktop-sessions-turn').length,
    sample_badge_count: [...sessionsRoot.querySelectorAll('.desktop-sample-badge')]
      .filter((node) => node.textContent.includes('示例 / 测试数据')).length,
    left_gutter: sessionListRect.left - sessionStageRect.left,
    bottom_gutter: sessionStageRect.bottom - sessionListRect.bottom,
  };

  window.__Desktop_NATIVE_STAGE__ = 'library';
  app.activate('library');
  const libraryRoot = document.querySelector('[data-desktop-route="library"] #desktop-library-preview');
  libraryRoot.querySelector('.desktop-library-card')?.click();
  await wait(200);
  const library = {
    detail_open: libraryRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'false',
    empty_visible: !libraryRoot.querySelector('#library-empty').hidden,
    card_count: libraryRoot.querySelectorAll('.desktop-library-card').length,
    close_text: libraryRoot.querySelector('#library-close').textContent.trim(),
    close_control: accessibleBackIcon(libraryRoot.querySelector('#library-close')),
    duplicate_close_count: libraryRoot.querySelectorAll('#library-close').length,
  };

  window.__Desktop_NATIVE_STAGE__ = 'work-log';
  app.activate('work-log');
  const workLogRoot = document.querySelector('[data-desktop-route="work-log"] #desktop-worklog-preview');
  workLogRoot.querySelector('.desktop-worklog-card')?.click();
  await waitUntil(() => {
    const ratio = rectRatio(workLogRoot.querySelector('#desktop-central'), workLogRoot.querySelector('#desktop-right-panel'));
    return workLogRoot.querySelector('#desktop-right-panel').getAttribute('aria-hidden') === 'false'
      && ratio >= 0.58 && ratio <= 0.62;
  });
  const workLog = {
    close_text: workLogRoot.querySelector('#worklog-close').textContent.trim(),
    close_control: accessibleBackIcon(workLogRoot.querySelector('#worklog-close')),
    central_ratio: rectRatio(workLogRoot.querySelector('#desktop-central'), workLogRoot.querySelector('#desktop-right-panel')),
    duplicate_close_count: workLogRoot.querySelectorAll('#worklog-close').length,
  };

  window.__Desktop_NATIVE_STAGE__ = 'inbox-pdf';
  app.activate('inbox');
  const inboxRoot = document.querySelector('[data-desktop-route="inbox"] #desktop-inbox-preview');
  await window.Memorive?.inboxBridge.refresh();
  const realCard = inboxRoot.querySelector('[data-item-id=__REAL_ITEM_ID__]');
  if (!realCard) throw new Error('INBOX_REAL_PDF_CARD_MISSING_AFTER_REFRESH');
  realCard?.click();
  await waitUntil(() => (
    inboxRoot.querySelector('#inbox-preview canvas.desktop-inbox-pdf-canvas')?.dataset.rendered === 'true'
    || (!inboxRoot.querySelector('#inbox-toast').hidden
      && inboxRoot.querySelector('#inbox-toast').textContent.includes('只读预览失败'))
  ));
  await wait(260);
  const pdfCanvas = inboxRoot.querySelector('#inbox-preview canvas.desktop-inbox-pdf-canvas');
  if (pdfCanvas?.dataset.rendered !== 'true') {
    throw new Error('PDF_PREVIEW_FAILED:' + inboxRoot.querySelector('#inbox-toast').textContent.trim());
  }
  const inboxCentral = inboxRoot.querySelector('#desktop-central');
  const inboxDetail = inboxRoot.querySelector('#desktop-right-panel');
  const inboxWorkspace = document.querySelector('#desktop-shell .desktop-workspace');
  const inboxNavigation = document.querySelector('#desktop-shell .desktop-navigation');
  const pdf = {
    card_present: Boolean(realCard),
    selected: realCard?.getAttribute('aria-selected') === 'true',
    title: inboxRoot.querySelector('#inbox-detail-title').textContent.trim(),
    detail_open: inboxDetail.getAttribute('aria-hidden') === 'false',
    primary_ratio: rectRatio(inboxCentral, inboxDetail),
    workspace_width: inboxWorkspace.getBoundingClientRect().width,
    navigation_width: inboxNavigation.getBoundingClientRect().width,
    central_width: inboxCentral.getBoundingClientRect().width,
    detail_width: inboxDetail.getBoundingClientRect().width,
    right_size_css: getComputedStyle(inboxWorkspace).getPropertyValue('--desktop-right-size').trim(),
    pdf_canvas_present: Boolean(pdfCanvas),
    pdf_canvas_rendered: pdfCanvas?.dataset.rendered === 'true',
    pdf_canvas_width: pdfCanvas?.width || 0,
    pdf_canvas_height: pdfCanvas?.height || 0,
    pdf_page_status: inboxRoot.querySelector('.desktop-inbox-pdf-page-status')?.textContent.trim() || '',
    pdf_embed_absent: !inboxRoot.querySelector('#inbox-preview embed, #inbox-preview object, #inbox-preview iframe'),
    sample_label_absent: !realCard?.textContent.includes('示例 / 测试数据'),
  };

  window.__Desktop_NATIVE_STAGE__ = 'appearance-and-startup';
  const fileTitleBeforeLanguageChange = inboxRoot.querySelector('#inbox-detail-title').textContent.trim();
  const viewName = document.getElementById('desktop-view-name');
  const logo = document.getElementById('desktop-logo');
  const tooltipTarget = document.getElementById('desktop-toggle-left');
  const tooltip = document.getElementById('desktop-tooltip');
  const tooltipVisible = () => Boolean(
    tooltip
    && !tooltip.hidden
    && getComputedStyle(tooltip).display !== 'none'
    && tooltip.textContent.trim()
  );
  const languageLabels = () => {
    const select = settingsRoot.querySelector('#settings-language');
    const shell = select.closest('.desktop-settings-select-shell');
    return {
      native: [...select.options].map((option) => option.textContent.trim()),
      enhanced: [...shell.querySelectorAll('.desktop-settings-select-menu button')]
        .map((button) => button.textContent.trim()),
    };
  };
  const collectHeaderMetrics = () => app.routes.map((route) => {
    app.activate(route);
    const surface = document.querySelector(`[data-desktop-route="${route}"]`);
    const header = surface.querySelector('.page-header');
    const eyebrow = header.querySelector('.page-heading > .page-eyebrow');
    const title = header.querySelector('.page-heading > h2');
    const headerRect = header.getBoundingClientRect();
    const titleRect = title.getBoundingClientRect();
    const titleStyle = getComputedStyle(title);
    return {
      route,
      header_height: headerRect.height,
      title_top_in_header: titleRect.top - headerRect.top,
      title_font_size: Number.parseFloat(titleStyle.fontSize),
      title_line_height: Number.parseFloat(titleStyle.lineHeight),
      eyebrow_visibility: !eyebrow?.getClientRects().length ? 'hidden' : getComputedStyle(eyebrow).visibility,
      content_fits: [...header.querySelectorAll('h2,button,select,.count-badge')].filter(n=>n.getClientRects().length&&getComputedStyle(n).visibility!=='hidden').every(n=>{
        const r=n.getBoundingClientRect();return r.bottom<=headerRect.bottom+1&&r.right<=headerRect.right+1&&r.left>=headerRect.left-1;
      }),
    };
  });
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'zh-CN',
    font_scale_percent: 100,
    show_full_tooltips: false,
  });
  const chineseHeaderMetrics = collectHeaderMetrics();
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'en-US',
    font_scale_percent: 100,
    show_full_tooltips: false,
  });
  const englishHeaderMetrics = collectHeaderMetrics();
  const headers = {
    chinese: chineseHeaderMetrics,
    english: englishHeaderMetrics,
    english_eyebrows_hidden: englishHeaderMetrics.every((row) => row.eyebrow_visibility === 'hidden'),
    responsive_headers_fit: [...chineseHeaderMetrics,...englishHeaderMetrics].every(row=>row.content_fits),
  };
  app.activate('inbox');
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'en-US',
    font_scale_percent: 130,
    show_full_tooltips: false,
  });
  tooltipTarget.dispatchEvent(new MouseEvent('mouseenter'));
  await wait(430);
  const firstDisabledTooltipHidden = !tooltipVisible();
  const firstBasicTooltipVisible = tooltipVisible() && document.getElementById('desktop-tooltip').textContent === tooltipTarget.getAttribute('aria-label');
  const englishFontSize = Number.parseFloat(getComputedStyle(viewName).fontSize);
  const english = {
    view_name: viewName.textContent.trim(),
    settings_nav: [...document.querySelectorAll('#desktop-shell .desktop-nav-item')]
      .some((node) => node.textContent.trim() === 'Settings'),
    file_title_unchanged: inboxRoot.querySelector('#inbox-detail-title').textContent.trim()
      === fileTitleBeforeLanguageChange,
    native_title_removed: !logo.hasAttribute('title'),
    no_tooltip_marker: logo.hasAttribute('data-desktop-no-tooltip'),
    tooltips_dataset: document.body.dataset.desktopTooltips,
    font_size: englishFontSize,
    language_labels: languageLabels(),
    disabled_tooltip_hidden: firstDisabledTooltipHidden,
    basic_tooltip_visible: firstBasicTooltipVisible,
  };
  tooltipTarget.dispatchEvent(new MouseEvent('mouseleave'));
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'ja-JP',
    font_scale_percent: 90,
    show_full_tooltips: true,
  });
  tooltipTarget.dispatchEvent(new MouseEvent('mouseenter'));
  await wait(430);
  const firstEnabledTooltipVisible = tooltipVisible();
  const japanese = {
    view_name: viewName.textContent.trim(),
    settings_nav: [...document.querySelectorAll('#desktop-shell .desktop-nav-item')]
      .some((node) => node.textContent.trim() === '設定'),
    file_title_unchanged: inboxRoot.querySelector('#inbox-detail-title').textContent.trim()
      === fileTitleBeforeLanguageChange,
    native_title_removed: !logo.hasAttribute('title'),
    no_tooltip_marker: logo.hasAttribute('data-desktop-no-tooltip'),
    tooltips_dataset: document.body.dataset.desktopTooltips,
    font_size: Number.parseFloat(getComputedStyle(viewName).fontSize),
    language_labels: languageLabels(),
    enabled_tooltip_visible: firstEnabledTooltipVisible,
  };
  tooltipTarget.dispatchEvent(new MouseEvent('mouseleave'));
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'ja-JP',
    font_scale_percent: 90,
    show_full_tooltips: false,
  });
  tooltipTarget.dispatchEvent(new MouseEvent('mouseenter'));
  await wait(430);
  const secondDisabledTooltipHidden = !tooltipVisible();
  const secondBasicTooltipVisible = tooltipVisible() && document.getElementById('desktop-tooltip').textContent === tooltipTarget.getAttribute('aria-label');
  tooltipTarget.dispatchEvent(new MouseEvent('mouseleave'));
  app.applyPreferences({
    ...settingsSavedState.settings.preferences,
    language: 'ja-JP',
    font_scale_percent: 90,
    show_full_tooltips: true,
  });
  tooltipTarget.dispatchEvent(new MouseEvent('mouseenter'));
  await wait(430);
  const secondEnabledTooltipVisible = tooltipVisible();
  tooltipTarget.dispatchEvent(new MouseEvent('mouseleave'));
  const startupRestored = app.initializeFromPersistedState(
    { state: { route: 'messages', filters: {} } },
    { settings: { preferences: {
      ...settingsSavedState.settings.preferences,
      language: 'en-US',
      restore_last_view: true,
    } } },
  );
  const startupHome = app.initializeFromPersistedState(
    { state: { route: 'work-log', filters: {} } },
    { settings: { preferences: {
      ...settingsSavedState.settings.preferences,
      language: 'zh-CN',
      restore_last_view: false,
    } } },
  );
  app.applyPreferences(settingsSavedState.settings.preferences);
  app.activate('inbox');
  const appearance = {
    english,
    japanese,
    headers,
    font_scale_changes_geometry: english.font_size > japanese.font_size * 1.35,
    restored_document_setting_absent: !settingsRoot.querySelector('#settings-restore-document'),
    tooltip_repeat_cycle: {
      first_disabled_hidden: firstDisabledTooltipHidden,
      first_basic_visible: firstBasicTooltipVisible,
      first_enabled_visible: firstEnabledTooltipVisible,
      second_disabled_hidden: secondDisabledTooltipHidden,
      second_basic_visible: secondBasicTooltipVisible,
      second_enabled_visible: secondEnabledTooltipVisible,
    },
  };
  const startup = {
    restored_route: startupRestored.route,
    restored_enabled: startupRestored.restore_last_view,
    disabled_route: startupHome.route,
    disabled_enabled: startupHome.restore_last_view,
  };
  const sampleBadges = [...document.querySelectorAll('.desktop-sample-badge')]
    .filter((node) => node.textContent.includes('示例 / 测试数据')).length;
  return { home, routeRows, settings, messages, sessions, library, workLog, pdf, appearance, startup, sampleBadges };
})().catch((error) => ({
  __error__: String(error?.stack || error),
  stage: window.__Desktop_NATIVE_STAGE__ || 'unknown',
}))
