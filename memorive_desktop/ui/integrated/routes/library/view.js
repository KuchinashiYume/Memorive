/* Draws the library page from what bridge.js loaded: the paper cards (a paper by its short name), the filters, the
   search and the selected paper's files and bibliography, where its short name can be changed. Its keyed text is in
   messages.js. Publishes Memorive.libraryView for bridge.js. */
  (() => {
    const root = document.getElementById('desktop-library-preview');
    const preview = Memorive.frames.library;
    if (!root || !preview) return;
    const q = (selector) => root.querySelector(selector);
    const qa = (selector) => [...root.querySelectorAll(selector)];
    let mode = 'literature';
    let activeFilter = 'all';
    let pageInfo = null;
    const searchTerm = () => q('#library-search').value.trim();
    const getQuery = () => ({view:mode, status_filter:mode === 'literature' ? activeFilter : 'all', kind_filter:mode === 'memorive' ? activeFilter : 'all',
      search:searchTerm(), ...(mode === 'literature' ? Memorive.libraryStorage?.query() : {})});
    const queryChanged = () => root.dispatchEvent(new CustomEvent('desktop:library-query'));
    const cards = () => qa('.desktop-library-card');
    const options = {
      literature: [
        ['all', '全部', '全部状态'],
        ['pending', '未处理', '未处理'],
        ['complete', '已完成', '已完成'],
        ['error', '异常', '异常'],
      ],
      memorive: [
        ['all', '全部', '全部类型'],
        ['daily', '日报', '日报'],
        ['weekly', '周报', '周报'],
        ['monthly', '月报', '月报'],
        ['conversation', '对话分析', '对话分析'],
        ['other', '其他正式文档', '其他正式文档'],
      ],
    };
    const filterButton = q('#library-filter-button');
    const filterMenu = q('#library-filter-menu');
    const toastReducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)') || { matches:false };
    let toastTimer = 0;
    let toastFadeTimer = 0;
    let toastVersion = 0;

    const formatLibraryCardTime = (raw) => {
      const value = String(raw || '').trim();
      const parsed = new Date(value);
      if (!value || Number.isNaN(parsed.getTime())) return value || '—';
      const now = new Date();
      const sameDay = parsed.getFullYear() === now.getFullYear()
        && parsed.getMonth() === now.getMonth()
        && parsed.getDate() === now.getDate();
      const time = new Intl.DateTimeFormat('zh-CN', {
        hour:'2-digit', minute:'2-digit', hour12:false
      }).format(parsed);
      if (sameDay) return `今天 ${time}`;
      return new Intl.DateTimeFormat('zh-CN', {
        month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false
      }).format(parsed).replaceAll('/', '-');
    };

    // The library's statuses are four characters long, so that the capsules line up: the services' shorter or
    // longer ones are shown so here (shared/words.js translates them). 执行异常, 复核通过 and 部分完成 are already so.
    const STATUS_LABELS = Object.freeze({
      '待人工复核':'等待复核', '待复核':'等待复核', '处理中':'正在处理', '已暂停':'任务暂停', '已取消':'任务取消',
      '源文件不可用':'原件丢失', '已完成':'全部完成',
    });
    const statusLabel = (status) => STATUS_LABELS[status] || status;

    const libraryStatusTone = (status) => {
      const value = String(status || '');
      if (value === '待复核' || value.includes('待') || value === 'pending') return 'yellow';
      if (value === '复核通过' || value.includes('完成') || value === 'complete') return 'green';
      if (value.includes('异常') || value === 'error' || value === '源文件不可用') return 'red';
      return 'neutral';
    };

    const clearToastTimers = () => {
      window.clearTimeout(toastTimer);
      window.clearTimeout(toastFadeTimer);
      toastTimer = 0;
      toastFadeTimer = 0;
    };

    const hideToast = ({ animate = true } = {}) => {
      const toast = q('#library-toast');
      clearToastTimers();
      const version = ++toastVersion;
      if (toast.hidden) return;
      if (!animate || toastReducedMotion.matches) {
        toast.hidden = true;
        toast.classList.remove('is-fading');
        return;
      }
      toast.classList.add('is-fading');
      toastFadeTimer = window.setTimeout(() => {
        if (version !== toastVersion) return;
        toast.hidden = true;
        toast.classList.remove('is-fading');
        toastFadeTimer = 0;
      }, 280);
    };

    // Beside "source changed" of an original Zotero keeps: an icon to process the new version (memo.connection_queue, kind
    // process, as the button of a connected paper in Settings › Research Chat & Connections). row.reprocess is given only
    // when a sync of Zotero brought other bytes; before that the icon stays, greyed, and its tip says to sync first. The
    // new version becomes a paper of its own; this one and its cards stay. The request id is this paper's and the
    // source's, so pressing again gives back the queued action. An original Obsidian keeps gets no icon.
    const reprocessButton = (card) => {
      let target = null;
      try { target = card.dataset.reprocess ? JSON.parse(card.dataset.reprocess) : null; } catch (_error) { target = null; }
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'icon-button desktop-toolbar-icon desktop-toolbar-soft desktop-action-redo desktop-library-reprocess';
      const tip = target ? 'storage.held.reprocess' : 'storage.held.changed.sync';
      Memorive.i18n.set(button, tip, null, 'aria-label');
      Memorive.i18n.set(button, tip, null, 'tip');
      if (!target) {
        button.setAttribute('aria-disabled', 'true');
        button.addEventListener('click', () => showToast(Memorive.i18n.text('storage.held.changed.sync')));
        return button;
      }
      button.addEventListener('click', () => Memorive.controls.busy(button, async () => {
        await Memorive.service.call('memo.connection_queue', {
          connection_id:target.connection_id, source_id:target.source_id, kind:'process',
          request_id:`reprocess:${card.dataset.id}:${target.source_id}`,
        });
        showToast(Memorive.i18n.text('storage.held.reprocess.queued'));
      }).catch(error => showToast(Memorive.i18n.text(String(error?.message || error).includes('ATTACHMENT_REQUIRED')
        ? 'storage.held.changed.sync' : 'storage.held.reprocess.failed'))));
      return button;
    };

    const showToast = (message) => {
      const toast = q('#library-toast');
      clearToastTimers();
      const version = ++toastVersion;
      q('#library-toast-copy').textContent = message;
      toast.classList.remove('is-fading');
      toast.hidden = false;
      toastTimer = window.setTimeout(() => {
        if (version === toastVersion) hideToast({ animate:true });
      }, 5000);
    };

    const closeFilterMenu = (restoreFocus = false) => {
      filterMenu.hidden = true;
      filterButton.setAttribute('aria-expanded', 'false');
      if (restoreFocus) filterButton.focus();
    };

    const closeDetail = (restoreFocus = true) => {
      const selected = q('.desktop-library-card[aria-selected="true"]');
      cards().forEach((card) => {
        card.setAttribute('aria-selected', 'false');
        card.setAttribute('aria-expanded', 'false');
      });
      preview.setInspector(false);
      endRename();
      if (restoreFocus && selected && !selected.hidden) requestAnimationFrame(() => selected.focus({ preventScroll:true }));
    };

    const renderFilterMenu = () => {
      filterMenu.replaceChildren();
      filterMenu.setAttribute('aria-label', mode === 'literature' ? '文献状态' : 'Memorive 文档类型');
      options[mode].forEach(([value, menuLabel]) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.setAttribute('role', 'option');
        button.setAttribute('aria-selected', String(value === activeFilter));
        button.dataset.filter = value;
        button.textContent = menuLabel;
        filterMenu.append(button);
      });
      const selectedOption = options[mode].find(([value]) => value === activeFilter) || options[mode][0];
      q('#library-filter-label').textContent = selectedOption[2];
    };

    const applyFilters = () => {
      let visible = 0;
      cards().forEach((card) => {
        const show = card.dataset.mode === mode && (pageInfo || activeFilter === 'all' || card.dataset.filter === activeFilter);
        card.hidden = !show;
        if (show) visible += 1;
      });
      q('#library-count').textContent = pageInfo ? `${visible} / ${pageInfo.totalCount}` : String(visible);
      q('#library-empty').hidden = visible > 0;
      const emptyCopy = q('#library-empty-copy');
      if (searchTerm()) Memorive.i18n.set(emptyCopy, 'library.search.none', {term:searchTerm()});
      // Only one storage location is shown (storage.js): it is the place that has no papers, not the time.
      else if (mode === 'literature' && Memorive.libraryStorage?.query().storage_filter) Memorive.i18n.set(emptyCopy, 'library.location.none');
      else {
        Memorive.i18n.set(emptyCopy, null);
        emptyCopy.textContent = mode === 'literature' ? '最近 30 天没有文献活动' : '最近 30 天没有 Memorive 正式文档';
      }
      const selected = q('.desktop-library-card[aria-selected="true"]');
      if (selected?.hidden) closeDetail(false);
    };

    const setLibraryMode = (nextMode) => {
      if (!Object.prototype.hasOwnProperty.call(options, nextMode)) return false;
      const changed = mode !== nextMode;
      mode = nextMode;
      activeFilter = 'all';
      closeFilterMenu();
      closeDetail(false);
      const modeButton = q('#library-mode');
      const targetLabel = mode === 'literature' ? '切换到 Memorive 文档' : '切换到文献';
      modeButton.dataset.mode = mode;
      modeButton.setAttribute('aria-label', targetLabel);
      modeButton.dataset.desktopTip = targetLabel;
      modeButton.removeAttribute('title');
      q('#library-mode-title').setAttribute('aria-label', targetLabel);
      q('#library-mode-title').dataset.desktopTip = targetLabel;
      q('#library-mode-label').textContent = mode === 'literature' ? '文献' : 'Memorive 文档';
      renderFilterMenu();
      applyFilters();
      root.dispatchEvent(new CustomEvent('desktop:library-rendered'));
      if (changed) queryChanged();
      return true;
    };

    const renderRows = (rows, info = {}) => {
      pageInfo = info.paginated ? {totalCount:Number(info.totalCount) || 0} : null;
      const list = q('#library-list');
      const elements = (Array.isArray(rows) ? rows : []).map((row) => {
        const card = document.createElement('article');
        card.className = 'desktop-library-card';
        card.tabIndex = 0;
        card.setAttribute('aria-selected', 'false');
        card.setAttribute('aria-expanded', 'false');
        card.dataset.id = String(row.artifact_id || '');
        card.dataset.mode = row.mode === 'memorive' ? 'memorive' : 'literature';
        card.dataset.filter = row.mode === 'memorive'
          ? (row.report_period || (row.kind === '对话分析' ? 'conversation' : 'other'))
          : ({pending:'pending', complete:'complete', error:'error'}[row.status] || 'all');
        card.dataset.type = String(row.kind || '资料');
        // A paper is shown by its short name, "Zhang2024 Sleep and memory" (library/bibliography.jsonl), with the
        // name its file had as the second line; any other row by its own name.
        card.dataset.shortName = String(row.short_name || '');
        card.dataset.shortNameEdited = String(row.short_name_edited === true);
        card.dataset.fileName = String(row.display_name || '');
        card.dataset.bibliography = JSON.stringify(row.bibliography || null);
        card.dataset.title = card.dataset.shortName || String(row.display_name || '未命名资料');
        card.dataset.time = String(row.updated_at || '—');
        card.dataset.status = String(row.status || '—');
        card.dataset.source = Array.isArray(row.lineage) ? row.lineage.join(' · ') : '—';
        card.dataset.sourceFile = String(
          row.source_file_name || String(row.relative_path || '—').split(/[\\/]/).pop()
        );
        card.dataset.sourceFileExists = String(
          row.source_file_exists === true || (!('source_file_exists' in row) && row.file_exists === true)
        );
        card.dataset.sourceFileDescriptor = JSON.stringify(row.source_file || {});
        card.dataset.fileState = String(row.file_state || '—');
        // An original kept in Zotero or Obsidian that is gone from there, or is another version now.
        card.dataset.held = (/HELD_ELSEWHERE_(MISSING|CHANGED)/.exec(String(row.source_error_code || '')) || [])[1]?.toLowerCase() || '';
        card.dataset.heldBy = String(row.source_held_by || '');
        // A changed one that a sync of Zotero brought in: {connection_id, source_id} for memo.connection_queue.
        card.dataset.reprocess = row.reprocess ? JSON.stringify(row.reprocess) : '';
        card.dataset.products = Array.isArray(row.products) ? row.products.join('|') : '';
        card.dataset.productFiles = JSON.stringify(
          Array.isArray(row.product_files) ? row.product_files : []
        );
        card.dataset.libraryFiles = JSON.stringify(
          Array.isArray(row.library_files) ? row.library_files : []
        );
        card.dataset.external = String(row.external_target || '');
        card.dataset.task = String(row.task_id || row.task || '');
        card.dataset.productKind = String(row.product_kind || '');
        card.dataset.researchRunId = String(row.research_run_id || '');
        card.dataset.sourceSessionId = String(row.source_session_id || '');
        card.dataset.sourceSnapshotSha256 = String(row.source_snapshot_sha256 || '');
        card.dataset.draftId = String(row.draft_id || '');
        card.dataset.draftSha256 = String(row.draft_sha256 || '');
        card.dataset.itemCount = String(Number(row.item_count || 0));
        card.dataset.directOpenSupported = String(row.direct_file_open_supported !== false);
        // Of a paper whose task stopped half way only the review reports are here: there is nothing to confirm.
        card.dataset.partial = String(row.partial_result === true);
        card.dataset.reviewOpened = String(row.review_opened === true);
        card.dataset.reviewConfirmed = String(row.review_confirmed === true);
        card.dataset.reviewFilesValid = String(row.review_files_valid !== false);
        card.dataset.reviewOpenedAt = String(row.review_opened_at || '');
        card.dataset.reviewConfirmedAt = String(row.review_confirmed_at || '');
        // The files a person opens before confirming a paper (core-card, and core-analysis when the plan made one),
        // and those of them that are missing; null when not known (documents/library/paper_review.py).
        card.dataset.reviewRequired = JSON.stringify(row.review_required ?? null);
        card.dataset.reviewMissing = JSON.stringify(row.review_missing ?? null);
        // Where the paper is kept, and the paper itself by the hash of its source document (storage.js).
        card.dataset.storage = JSON.stringify(row.storage || null);
        card.dataset.processing = row.processing ? JSON.stringify(row.processing) : '';
        // Analyses asked of the paper's card, their review counts and what a new question names (analyses.js).
        card.dataset.askedAnalyses = JSON.stringify(Array.isArray(row.asked_analyses) ? row.asked_analyses : []);
        card.dataset.analysisReviews = row.analysis_reviews ? JSON.stringify(row.analysis_reviews) : '';
        card.dataset.cardAnalysisRefs = row.card_analysis_refs ? JSON.stringify(row.card_analysis_refs) : '';
        card.dataset.paper = (Array.isArray(row.lineage) ? row.lineage : []).find((item) => String(item).startsWith('sha256:'))?.slice(7) || '';

        const copy = document.createElement('div');
        copy.className = 'desktop-library-card-copy';
        const title = document.createElement('strong');
        title.textContent = card.dataset.title;
        // Names a narrow list cuts: the whole of them on hover (shared/app.js keeps a dynamic title).
        title.title = title.dataset.desktopDynamicTitle = card.dataset.title;
        const meta = document.createElement('small');
        const fileLine = card.dataset.shortName && card.dataset.fileName && card.dataset.fileName !== card.dataset.shortName;
        meta.textContent = fileLine ? card.dataset.fileName : card.dataset.type;
        if (fileLine) meta.title = meta.dataset.desktopDynamicTitle = card.dataset.fileName;
        copy.append(title, meta);
        const time = document.createElement('time');
        time.dateTime = card.dataset.time;
        time.textContent = formatLibraryCardTime(card.dataset.time);
        time.title = card.dataset.time;
        // The state as a dot with its word on hover and, for a paper a task made, the task icon that opens where its
        // processing is, as on the inbox's processed rows.
        const badge = document.createElement('span');
        badge.className = 'badge desktop-library-row-state';
        const statusDot = document.createElement('span');
        statusDot.className = `status-dot desktop-library-status-dot ${libraryStatusTone(card.dataset.status)}`;
        statusDot.setAttribute('role', 'img');
        statusDot.dataset.wordsLabel = 'library';
        if (card.dataset.held) {
          statusDot.className = `status-dot desktop-library-status-dot ${card.dataset.held === 'changed' ? 'yellow' : 'red'}`;
          Memorive.i18n.set(statusDot, `storage.held.${card.dataset.held}.status`, null, 'tip');
          Memorive.i18n.set(statusDot, `storage.held.${card.dataset.held}.status`, null, 'aria-label');
        } else {
          statusDot.dataset.desktopTip = statusLabel(card.dataset.status);
          statusDot.setAttribute('aria-label', statusDot.dataset.desktopTip);
        }
        badge.append(statusDot);
        if (card.dataset.task) {
          const open = document.createElement('button');
          open.type = 'button';
          open.className = 'icon-button desktop-toolbar-icon desktop-toolbar-ghost desktop-action-current-task';
          Memorive.i18n.set(open, 'inbox.processed.open', null, 'tip');
          Memorive.i18n.set(open, 'inbox.processed.open', null, 'aria-label');
          open.addEventListener('click', (event) => {
            event.stopPropagation();
            void Memorive.currentTaskBridge?.openTask(card.dataset.task);
          });
          open.addEventListener('keydown', (event) => event.stopPropagation());
          badge.append(open);
        }
        const arrow = document.createElement('span');
        arrow.textContent = '›';
        card.append(copy, time, badge, arrow);
        return card;
      });
      if (info.append) list.append(...elements); else list.replaceChildren(...elements);
      const hasLiteratureRows = cards().some((card) => card.dataset.mode === 'literature');
      const hasProsRows = cards().some((card) => card.dataset.mode === 'memorive');
      if (!pageInfo && mode === 'literature' && !hasLiteratureRows && hasProsRows) {
        setLibraryMode('memorive');
      } else {
        applyFilters();
      }
      root.dispatchEvent(new CustomEvent('desktop:library-rendered'));
      return cards().length;
    };

    const createFileButton = (descriptor) => {
      const value = typeof descriptor === 'string'
        ? { file_name:descriptor, artifact_id:'', role:'product' }
        : (descriptor || {});
      const filename = String(value.file_name || value.filename || '未命名文件');
      const displayName = String(value.display_name || filename);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'desktop-library-file-action desktop-link-external desktop-action-external';
      if (value.divider_before === true) button.classList.add('is-support-boundary');
      button.textContent = displayName;
      button.dataset.wordsLabel = 'library';
      button.title = `${filename} · 在文件资源管理器中显示`;
      button.setAttribute('aria-label', `${displayName}，在文件资源管理器中显示`);
      button.dataset.filename = filename;
      button.dataset.artifactId = String(value.artifact_id || '');
      button.dataset.fileRole = String(value.role || 'product');
      if(value.literature_review){
        const group=document.createElement('span');
        group.className='paper-review-library-report';
        group.append(button);
        const badge=Memorive.review?.reportButton(value.literature_review);
        if(badge)group.append(badge);
        return group;
      }
      return button;
    };

    // In the basic information of a paper: where its short name came from, its file's name and its bibliography.
    const showPaperRows = (card) => {
      qa('[data-library-paper-row]').forEach((element) => element.remove());
      const processing = card.dataset.processing ? JSON.parse(card.dataset.processing) : null;
      if (processing) {
        // A delivered paper: its products are listed by id here, how each went missing is in processing itself.
        const badge = document.createElement('span');
        badge.className = 'badge';
        Memorive.workflowPath.showOutcome(badge, {...processing, control_state:'SUCCEEDED',
          missing_products:(processing.missing_products || []).map((row) => row.artifact_id)});
        if (!badge.hidden) {
          const name = document.createElement('dt');
          Memorive.i18n.set(name, 'library.processing');
          const shown = document.createElement('dd');
          shown.append(badge);
          name.dataset.libraryPaperRow = shown.dataset.libraryPaperRow = 'true';
          q('#library-detail-status').after(name, shown);
        }
      }
      if (!card.dataset.shortName) return;
      let about = null;
      try {
        about = JSON.parse(card.dataset.bibliography || 'null');
      } catch (_error) {
        about = null;
      }
      const authors = Array.isArray(about?.authors) ? about.authors.join('; ') : '';
      const fromBibliography = Boolean(about && (about.title || authors || about.year || about.doi));
      const made = card.dataset.shortNameEdited === 'true' ? 'library.short-name.edited'
        : fromBibliography ? 'library.short-name.made' : 'library.short-name.file';
      const rows = [
        ['library.short-name', {key:made}],
        ['library.file-name', card.dataset.fileName],
        ['library.paper.title', about?.title],
        ['library.paper.authors', authors],
        ['library.paper.year', about?.year],
        ['library.paper.doi', about?.doi],
      ];
      let after = q('#library-detail-status');
      rows.forEach(([term, value]) => {
        if (!value) return;
        const name = document.createElement('dt');
        Memorive.i18n.set(name, term);
        const shown = document.createElement('dd');
        if (value.key) Memorive.i18n.set(shown, value.key);
        else {
          shown.textContent = String(value);
          shown.dataset.desktopNoTranslate = 'true';
        }
        name.dataset.libraryPaperRow = 'true';
        shown.dataset.libraryPaperRow = 'true';
        after.after(name, shown);
        after = shown;
      });
    };

    // The short name of the open paper, written in place of its title (library.rename_paper); "" goes back to
    // the one made from its bibliography or file name.
    let renamingId = null;
    const selectedCard = () => q('.desktop-library-card[aria-selected="true"]');
    const endRename = () => {
      renamingId = null;
      q('#library-rename-line').hidden = true;
      q('#library-detail-title').hidden = false;
      q('#library-rename').hidden = !selectedCard()?.dataset.shortName;
    };
    const startRename = () => {
      const card = selectedCard();
      if (!card?.dataset.shortName) return;
      renamingId = card.dataset.id;
      const field = q('#library-rename-field');
      field.value = card.dataset.shortName;
      q('#library-detail-title').hidden = true;
      q('#library-rename').hidden = true;
      q('#library-rename-line').hidden = false;
      requestAnimationFrame(() => {
        field.focus();
        field.select();
      });
    };
    const renameProblem = (error) => {
      const message = String(error?.message || '');
      const reason = message.includes('LIBRARY_SHORT_NAME_INVALID') ? 'library.rename.too-long'
        : message.includes('LIBRARY_ARTIFACT_NOT_FOUND') ? 'library.rename.gone' : 'library.rename.again';
      showToast(Memorive.i18n.text('library.said.rename-failed', {reason:{key:reason}}));
    };
    const saveRename = async () => {
      const id = renamingId;
      if (!id) return;
      const name = q('#library-rename-field').value.trim();
      await Memorive.libraryBridge.renamePaper(id, name);
      endRename();
      showToast(Memorive.i18n.text(name ? 'library.said.renamed' : 'library.said.automatic'));
    };

    const openDetail = (card) => {
      if (card.getAttribute('aria-selected') === 'true' && preview.app.dataset.right === 'true') {
        // SAME_LIBRARY_ITEM_ALREADY_OPEN: keep the existing inspector.
        return;
      }
      const inspectorWasOpen = preview.app.dataset.right === 'true';
      cards().forEach((item) => {
        const current = item === card;
        item.setAttribute('aria-selected', String(current));
        item.setAttribute('aria-expanded', String(current));
      });
      q('#library-detail-type').textContent = card.dataset.type;
      const detailTitle = q('#library-detail-title');
      detailTitle.textContent = card.dataset.title;
      detailTitle.title = detailTitle.dataset.desktopDynamicTitle = card.dataset.title;
      q('#library-detail-time').textContent = Memorive.i18n.dateTime(card.dataset.time);
      const detailStatus = q('#library-detail-status');
      if (card.dataset.held) Memorive.i18n.set(detailStatus, `storage.held.${card.dataset.held}.status`);
      else {
        Memorive.i18n.set(detailStatus, null);
        detailStatus.textContent = statusLabel(card.dataset.status);
        // Analyses asked of the card are reviewed on their own: how many wait is part of the paper's status.
        const pending = Number(JSON.parse(card.dataset.analysisReviews || 'null')?.pending || 0);
        if (pending) {
          const state = document.createElement('span');
          if (card.dataset.reviewConfirmed === 'true') Memorive.i18n.set(state, 'library.analysis.card-confirmed');
          else state.textContent = statusLabel(card.dataset.status);
          const count = document.createElement('span');
          Memorive.i18n.set(count, 'library.analysis.pending', { count:pending });
          detailStatus.replaceChildren(state, document.createTextNode(' · '), count);
        }
      }
      q('#library-detail-id').textContent = card.dataset.id;
      q('#library-detail-source').textContent = card.dataset.source;
      showPaperRows(card);
      // A list drawn again while its name is being written keeps the editor open.
      if (renamingId !== card.dataset.id) endRename();
      root.dispatchEvent(new CustomEvent('desktop:library-detail', { detail:{ card } }));
      const isRefinement = card.dataset.productKind === 'SESSION_REFINEMENT';
      const isPaper = card.dataset.productKind === 'Core_ARTIFACT';
      const isResearch = ['RESEARCH_RESULT', 'AI_BRIEFING', 'RESEARCH_OPPORTUNITIES'].includes(card.dataset.productKind);
      let researchSection = q('#library-research-result');
      if (!researchSection) {
        researchSection = document.createElement('section');
        researchSection.id='library-research-result';
          researchSection.className=q('#library-files-section').className;
        q('#library-files-section').before(researchSection);
      }
      researchSection.hidden = !isResearch;
      if (isResearch) Memorive.research?.renderResult(card.dataset.researchRunId,researchSection)
        .catch(()=>{researchSection.textContent='资料读取失败，请刷新后重试';});

      const sourceContainer = q('#library-source-file');
      sourceContainer.replaceChildren();
      let sourceDescriptor = {};
      try {
        const parsed = JSON.parse(card.dataset.sourceFileDescriptor || '{}');
        if (parsed && typeof parsed === 'object') sourceDescriptor = parsed;
      } catch (_error) {
        sourceDescriptor = {};
      }
      if (!isRefinement && card.dataset.sourceFileExists === 'true') {
        sourceContainer.append(createFileButton({
          file_name:sourceDescriptor.file_name || card.dataset.sourceFile,
          display_name:sourceDescriptor.display_name || card.dataset.sourceFile,
          artifact_id:sourceDescriptor.artifact_id || card.dataset.id,
          role:'source',
        }));
      } else if (!isRefinement) {
        const missing = document.createElement('div');
        missing.className = 'desktop-library-file-missing';
        const filename = document.createElement('span');
        filename.textContent = card.dataset.sourceFile;
        const state = document.createElement('strong');
        if (card.dataset.held) Memorive.i18n.set(state, `storage.held.${card.dataset.held}`);
        else state.textContent = card.dataset.fileState || '文件不存在';
        if (card.dataset.held === 'changed' && card.dataset.heldBy === 'zotero') {
          const line = document.createElement('div');
          line.className = 'desktop-library-file-state';
          line.append(state, reprocessButton(card));
          missing.append(filename, line);
        } else missing.append(filename, state);
        sourceContainer.append(missing);
        if (card.dataset.held === 'changed') {
          const ask = document.createElement('p');
          ask.className = 'desktop-library-empty-copy';
          Memorive.i18n.set(ask, 'storage.held.changed.ask');
          sourceContainer.append(ask);
        }
      }

      const productContainer = q('#library-products');
      let productFiles = [];
      try {
        const parsed = JSON.parse(card.dataset.libraryFiles || '[]');
        if (Array.isArray(parsed)) productFiles = parsed;
      } catch (_error) {
        productFiles = [];
      }
      if (!productFiles.length) {
        try {
          const parsed = JSON.parse(card.dataset.productFiles || '[]');
          if (Array.isArray(parsed)) productFiles = parsed;
        } catch (_error) {
          productFiles = [];
        }
      }
      if (!productFiles.length) {
        productFiles = (card.dataset.products || '').split('|').filter(Boolean).map(
          (fileName) => ({ file_name:fileName, artifact_id:card.dataset.id, role:'product' })
        );
      }
      productContainer.replaceChildren(...productFiles.map((product) => createFileButton({
        ...product,
        role:'product'
      })));
      // Analyses asked of the card and confirmed in review (analyses.js), after the card's own files and before the
      // supporting ones.
      const asked = isPaper ? Memorive.libraryAnalyses?.files(card) || [] : [];
      const boundary = productContainer.querySelector('.is-support-boundary');
      const before = boundary && (boundary.parentElement === productContainer ? boundary : boundary.parentElement);
      asked.forEach((row) => productContainer.insertBefore(row, before || null));
      q('#library-products-empty').hidden = productFiles.length + asked.length > 0;
      q('#library-files-section').hidden = isRefinement || isResearch;

      const refinementSection = q('#library-refinement-section');
      // The ✓ of the review sits in the head, left of the close button (yume 11-28).
      q('#library-refinement-confirm').hidden=!(isRefinement||isPaper)||card.dataset.partial==='true';
      refinementSection.hidden = !isRefinement;
      if (isRefinement) {
        q('#library-go-session').textContent = card.dataset.sourceSessionId || '—';
        q('#library-go-session').disabled = !card.dataset.sourceSessionId;
        q('#library-refinement-items').textContent = `${card.dataset.itemCount || '0'} 项`;
        q('#library-refinement-draft-hash').textContent = card.dataset.draftSha256 || '—';
        q('#library-refinement-draft-hash').disabled = !card.dataset.draftSha256;
        q('#library-refinement-draft-hash').title = '打开该校验值绑定的精炼成品';
        q('#library-refinement-source-hash').textContent = card.dataset.sourceSnapshotSha256 || '—';
        q('#library-refinement-source-hash').disabled = !card.dataset.sourceSessionId;
        q('#library-refinement-source-hash').title = '前往该快照绑定的来源会话';
      }
      if (isRefinement || isPaper) {
        const confirmed = card.dataset.reviewConfirmed === 'true';
        const opened = card.dataset.reviewOpened === 'true';
        // A ✓ icon; what it needs or does is its tip (yume 11-28): what to open first, then "confirm review", and once
        // confirmed when. aria-disabled rather than disabled, so that the tip shows on hover (bridge.js ignores the click).
        const confirm = q('#library-refinement-confirm');
        const ready = opened && !confirmed;
        const tip = confirmed
          ? `复核通过 · ${formatLibraryCardTime(card.dataset.reviewConfirmedAt)}`
          : opened
            ? '确认复核'
            : isPaper ? (card.dataset.reviewFilesValid==='false'?'文件已变化或不可用，请重新核对当前版本':paperReviewTip(card)) : '请先打开结果';
        confirm.setAttribute('aria-disabled', String(!ready));
        confirm.setAttribute('aria-pressed', String(confirmed));
        // A keyed tip ({key, values}) follows the language; the others are translated by their Chinese wording.
        const help = q('#library-refinement-review-help');
        const keyed = typeof tip === 'object' ? tip : { key:null };
        [[confirm, 'aria-label'], [confirm, 'tip'], [help, null]]
          .forEach(([element, slot]) => Memorive.i18n.set(element, keyed.key, keyed.values, slot));
        if (!keyed.key) {
          confirm.setAttribute('aria-label', tip);
          confirm.dataset.desktopTip = tip;
          help.textContent = tip;
        }
      }

      const external = q('#library-external');
      external.hidden = isRefinement || !card.dataset.external;
      external.textContent = card.dataset.external || '';
      external.dataset.wordsLabel = 'library';
      external.title = card.dataset.external ? `在 ${card.dataset.external} 中打开` : '';
      q('#library-refinement-locate').hidden = !isRefinement;
      q('#library-refinement-open').hidden = !isRefinement;

      const taskSection = q('#library-task-section');
      taskSection.hidden = !card.dataset.task;
      q('#library-task-copy').textContent = card.dataset.task || '';
      preview.setInspector(true, inspectorWasOpen ? {} : { targetRatio:0.4 });
      requestAnimationFrame(() => q('#library-detail-title').focus({ preventScroll:true }));
    };
    // What a paper's ✓ waits for: the files its plan has a person open (Card.md alone for a base card), or the ones
    // missing, which keep it from being confirmed. Given as a message ({key, values}) so it follows the language.
    const REVIEW_FILES = Object.freeze({ 'core-card':'Card.md', 'core-analysis':'Analysis.md' });
    const paperReviewTip = (card) => {
      const files = (list) => (Array.isArray(list) ? list : []).map((id) => REVIEW_FILES[id] || id)
        .reduceRight((rest, name) => rest === null ? name : { key:'library.review.both', values:{ first:name, rest } }, null);
      const missing = files(JSON.parse(card.dataset.reviewMissing || 'null'));
      if (missing) return { key:'library.review.missing', values:{ files:missing } };
      const required = files(JSON.parse(card.dataset.reviewRequired || 'null'));
      return required ? { key:'library.review.open-first', values:{ files:required } } : '请先打开结果';
    };
    const openDetailById = (artifactId) => {
      const card = cards().find((item) => item.dataset.id === String(artifactId || ''));
      if (!card || card.hidden) return false;
      openDetail(card);
      return true;
    };

    const applyLibraryMode = () => setLibraryMode(
      mode === 'literature' ? 'memorive' : 'literature'
    );
    let libraryTransitionVersion = 0;
    let libraryTransitionTimer = 0;
    // The page title switches the mode too.
    q('#library-mode-title').addEventListener('click', () => q('#library-mode').click());
    q('#library-mode').addEventListener('click', () => {
      const list = q('#library-list');
      const version = ++libraryTransitionVersion;
      window.clearTimeout(libraryTransitionTimer);
      list.classList.remove('is-library-entering', 'is-library-leaving');
      if (toastReducedMotion.matches) {
        applyLibraryMode();
        return;
      }
      void list.offsetWidth;
      list.classList.add('is-library-leaving');
      libraryTransitionTimer = window.setTimeout(() => {
        if (version !== libraryTransitionVersion) return;
        applyLibraryMode();
        list.classList.remove('is-library-leaving');
        void list.offsetWidth;
        list.classList.add('is-library-entering');
        libraryTransitionTimer = window.setTimeout(() => {
          if (version === libraryTransitionVersion) list.classList.remove('is-library-entering');
        }, 180);
      }, 120);
    });

    filterButton.addEventListener('click', (event) => {
      event.stopPropagation();
      const willOpen = filterMenu.hidden;
      filterMenu.hidden = !willOpen;
      filterButton.setAttribute('aria-expanded', String(willOpen));
      if (willOpen) filterMenu.querySelector('[aria-selected="true"]')?.focus();
    });

    filterMenu.addEventListener('click', (event) => {
      event.stopPropagation();
      const option = event.target.closest('[data-filter]');
      if (!option) return;
      activeFilter = option.dataset.filter;
      renderFilterMenu();
      closeFilterMenu(true);
      applyFilters();
      queryChanged();
    });

    q('#library-list').addEventListener('click', (event) => {
      const card = event.target.closest('.desktop-library-card');
      if (card && !q('#library-list').classList.contains('bulk')) openDetail(card);
    });

    q('#library-list').addEventListener('keydown', (event) => {
      const card = event.target.closest('.desktop-library-card');
      if (!card || !['Enter', ' '].includes(event.key) || q('#library-list').classList.contains('bulk')) return;
      event.preventDefault();
      openDetail(card);
    });

    q('#library-source-file').addEventListener('click', (event) => {
      const file = event.target.closest('[data-filename]');
      if (file) showToast(`正在定位 ${file.dataset.filename}`);
    });

    q('#library-products').addEventListener('click', (event) => {
      const file = event.target.closest('[data-filename]');
      if (file) showToast(`正在定位 ${file.dataset.filename}`);
    });

    q('#library-external').addEventListener('click', () => showToast('已请求打开'));
    q('#library-go-task').addEventListener('click', () => showToast('正在打开关联任务'));
    q('#library-go-session').addEventListener('click', () => showToast('正在前往来源会话。'));
    q('#library-refinement-locate').addEventListener('click', () => showToast('正在文件管理器中定位精炼结果。'));
    q('#library-refinement-open').addEventListener('click', () => showToast('正在打开精炼结果。'));
    q('#library-rename').addEventListener('click', startRename);
    q('#library-rename-save').addEventListener('click', (event) => {
      void Memorive.controls.busy(event.currentTarget, saveRename).catch(renameProblem);
    });
    q('#library-rename-cancel').addEventListener('click', endRename);
    q('#library-rename-field').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        q('#library-rename-save').click();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        endRename();
        q('#library-detail-title').focus({ preventScroll:true });
      }
    });

    // The search asks the service again after a short pause in typing; closing it clears the word.
    let searchTimer = 0;
    q('#library-search-toggle').addEventListener('click', () => {
      q('#library-searchbox').hidden = false;
      q('#library-search-toggle').setAttribute('aria-expanded', 'true');
      q('#library-search').focus();
    });
    q('#library-search-clear').addEventListener('click', () => {
      const had = Boolean(searchTerm());
      window.clearTimeout(searchTimer);
      q('#library-search').value = '';
      q('#library-searchbox').hidden = true;
      q('#library-search-toggle').setAttribute('aria-expanded', 'false');
      if (had) queryChanged();
      q('#library-search-toggle').focus();
    });
    q('#library-search').addEventListener('input', () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(queryChanged, 200);
    });

    q('#library-close').addEventListener('click', () => closeDetail(true));
    q('#library-refresh').addEventListener('click', () => showToast('已刷新'));
    q('#library-toast button').addEventListener('click', () => hideToast({ animate:true }));
    document.addEventListener('click', (event) => {
      if (!q('.desktop-library-filter-wrap').contains(event.target)) closeFilterMenu();
    });
    root.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !filterMenu.hidden) {
        event.preventDefault();
        closeFilterMenu(true);
      } else if (event.key === 'Escape' && !q('#library-searchbox').hidden && q('#library-searchbox').contains(event.target)) {
        event.preventDefault();
        q('#library-search-clear').click();
      }
    });

    cards().forEach((card) => card.setAttribute('aria-expanded', 'false'));
    renderFilterMenu();
    applyFilters();
    Memorive.libraryView = Object.freeze({
      renderRows,
      getQuery,
      setMode:setLibraryMode,
      mode:() => mode,
      queryChanged,
      openDetailById,
      showToast,
      closeDetail:() => closeDetail(false)
    });
  })();

