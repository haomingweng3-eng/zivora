// Zivora's foreground belongs to the conversation. Only the user opens the work tray.
// The renderer still owns the identity button, timeline, request cards, editor and tools.
(() => {
  'use strict';

  function workSummary(current, mode) {
    if (!mode) return '';
    const waiting = current.requests.size;
    const workers = current.workers.size;
    const labels = [];
    if (waiting) labels.push(waiting + ' 项等你处理');
    if (workers) labels.push(workers + ' 项后台工作');
    return labels.join(' · ') || (current.phase === 'streaming' ? '正在回复' : '正在处理');
  }

  // Only include output from this conversation. The API lists pinned files first,
  // so choose the newest revision before sorting by time, not by response order.
  const revision = file => Number.isSafeInteger(file?.revision) && file.revision > 0 ? file.revision : 0;
  const newest = (a, b) => (b.created_at || 0) - (a.created_at || 0);
  function outputGroups(rows, chatId) {
    const groups = new Map(), seen = new Set();
    for (const row of rows ?? []) {
      if (!chatId || row?.chat_id !== chatId || typeof row.name !== 'string' || !row.name.trim() ||
          typeof row.id !== 'string' || !/^[\w-]+$/.test(row.id) || seen.has(row.id)) continue;
      seen.add(row.id);
      // Legacy records without a series stand alone, even for identical filenames.
      const series = typeof row.series_id === 'string' && row.series_id.trim();
      const key = series ? 'series:' + row.series_id : 'file:' + row.id;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    }
    return Array.from(groups, ([key, files]) => {
      files.sort((a, b) => revision(b) - revision(a) || newest(a, b));
      const [file] = files;
      // Do not fabricate missing revisions or offer two conflicting IDs for one version.
      const history = files.filter((row, i) => revision(row) && revision(row) < revision(file) &&
        revision(row) !== revision(files[i - 1]) && revision(row) !== revision(files[i + 1]));
      return { key, file, history };
    }).sort((a, b) => newest(a.file, b.file)).slice(0, 3);
  }
  function recentOutputs(rows, chatId) {
    return outputGroups(rows, chatId).map(group => group.file);
  }

  function fileInfo(file) {
    const labels = [];
    if (revision(file)) labels.push('第 ' + file.revision + ' 版');
    const kind = /^(?:text|image|application|audio|video)\/([a-z0-9]{2,7})$/i.exec(file.mime || '');
    if (kind && kind[1] !== 'plain') labels.push(kind[1].toUpperCase());
    if (Number.isSafeInteger(file.size) && file.size >= 0) {
      const n = file.size;
      labels.push(n < 1024 ? n + ' B' :
        n < 1048576 ? Math.round(n / 1024) + ' KB' : +(n / 1048576).toFixed(1) + ' MB');
    }
    return labels.join(' · ');
  }

  function mount({ readOutputs, saveOutput, openRoutines }) {
    function node(tag, cls, label) {
      const el = document.createElement(tag);
      if (cls) el.className = cls;
      if (label) el.textContent = label;
      return el;
    }
    function button(label, cls) {
      const el = node('button', cls, label);
      el.type = 'button';
      return el;
    }
    function link(id, name, page, external = false) {
      const el = node('a', 'zv-link', name);
      el.id = id;
      el.href = new URL(page, document.baseURI).href;
      if (external) {
        el.target = '_blank';
        el.rel = 'noopener';
      }
      return el;
    }

    const trigger = button('', 'zv-work-trigger');
    trigger.id = 'orca-tools';
    trigger.setAttribute('aria-haspopup', 'dialog');
    trigger.setAttribute('aria-controls', 'orca-dock');
    trigger.setAttribute('aria-label', '工作与更多工具');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.title = '查看这次对话的工作与文件';
    const icon = node('i', 'zv-work-symbol');
    icon.setAttribute('aria-hidden', 'true');
    trigger.append(icon, node('span', '', '工作'));

    const tray = node('dialog', 'zv-work');
    tray.id = 'orca-dock';
    tray.setAttribute('aria-labelledby', 'zv-work-title');
    const heading = node('header');
    const title = node('h2', '', '这次对话');
    title.id = 'zv-work-title';
    const close = button('×', 'zv-close');
    close.setAttribute('aria-label', '关闭工作详情');
    close.autofocus = true;
    heading.append(title, close);
    const progress = node('div', 'zv-progress');
    const summary = node('span');
    const jump = button('回到对话', 'zv-jump');
    progress.append(summary, jump);

    const outputs = node('section', 'zv-outputs');
    outputs.setAttribute('aria-label', '最近交付');
    const resultList = node('div');
    const resultInfo = node('p', 'zv-work-hint');
    resultInfo.setAttribute('role', 'status');
    outputs.append(node('h3', '', '最近交付'), resultList, resultInfo);
    const navigation = node('nav', 'zv-actions');
    navigation.setAttribute('aria-label', '工作工具');
    const routines = button('本对话的例行任务', 'zv-link');
    navigation.append(routines, link('orca-library-entry', '全部资料库', './library.html'),
      link('orca-settings-entry', '工作电脑与设置', './settings.html'));
    const other = node('details', 'zv-other');
    const screen = link('orca-screen-entry', '独立画面', './screen.html', true);
    const screenURL = new URL(screen.href);
    screenURL.searchParams.set('ws', location.origin.replace(/^http/, 'ws').replace(/:(\d+)$/, ':6081'));
    screen.href = screenURL.href;
    other.append(node('summary', '', '其他工具'), screen,
      link('orca-proto-entry', '对话原型', './chat-proto.html', true));
    tray.append(heading, progress, outputs, navigation, other);
    document.body.append(tray);

    let owner = null;
    let mode = '';
    let activeMain = null;
    let generation = 0;
    let readSequence = 0;
    let pendingRefresh = false;
    let destination = null;
    let syncPreviews = [];
    let histories = new Map();
    let redraw;
    const desktop = window.matchMedia?.('(min-width: 641px)');
    let tide;
    let shortcut;
    function position() {
      if (!tray.open) return;
      const rect = trigger.getBoundingClientRect();
      const top = Math.max(12, Math.min(rect.bottom + 8, innerHeight - 190));
      tray.style.setProperty('--zv-top', top + 'px');
      tray.style.setProperty('--zv-end', Math.max(12, Math.min(innerWidth - rect.right, innerWidth - 352)) + 'px');
    }
    function dismiss() {
      if (!tray.open) return;
      generation++;
      pendingRefresh = false;
      syncPreviews = [];
      histories.clear();
      redraw = null;
      tray.close();
      trigger.setAttribute('aria-expanded', 'false');
      resultList.replaceChildren();
      resultInfo.textContent = '';
    }
    function locate(id) {
      const request = owner?.requests.get(id);
      if (!request || mode !== 'waiting' || !owner.chatId || activeMain?.isConnected === false ||
          (owner.source && owner.source.readyState !== EventSource.OPEN)) return;
      if (request.sensitive && request.type !== 'AskForm') return;
      const expiry = request.type === 'Approval' && request.data?.detail?.expires_at;
      const deadline = Number.isFinite(expiry) && expiry > 0 ? expiry * 1000 : 0;
      if (deadline && deadline <= Date.now()) return;
      const key = CSS.escape(String(id));
      const row = activeMain?.querySelector('[data-row-key^="' + key + '@"], [data-entry-id="' + key + '"]');
      if (!row || !activeMain.contains(row) || row.closest('[hidden], [inert], [aria-hidden="true"]')) return;
      return { owner, id, row, deadline };
    }
    function syncShortcut() {
      const target = desktop?.matches && tide && activeMain?.contains(tide) && destination;
      if (shortcut) {
        const prev = shortcut.target;
        if (target && prev.owner === owner && prev.id === target.id && prev.row === target.row &&
            prev.deadline === target.deadline && shortcut.control.parentElement === tide) return;
        clearTimeout(shortcut.timer);
        shortcut.control.remove();
        shortcut = null;
      }
      if (!target) return;
      const control = button('查看请求', 'zv-request-link');
      control.title = '跳到这条请求，由你在原消息里决定';
      control.onclick = () => {
        if (shortcut?.control !== control || tray.open || !desktop.matches || !activeMain?.contains(control)) return;
        goToRequest(target);
      };
      tide.append(control);
      shortcut = { control, target };
      // The server owns expiry. Stop offering navigation at the known deadline,
      // even if the next status event arrives a little later.
      if (target.deadline) shortcut.timer = setTimeout(paint, Math.max(0, target.deadline - Date.now() + 1));
    }
    function paint() {
      destination = null;
      if (mode === 'waiting' && (tray.open || desktop?.matches)) {
        for (const id of owner.requests.keys()) {
          destination = locate(id);
          if (destination) break;
        }
      }
      syncShortcut();
      if (!tray.open) return;
      for (const update of syncPreviews) update();
      const text = workSummary(owner, mode);
      if (summary.textContent !== text) summary.textContent = text;
      progress.hidden = !text;
      jump.hidden = !destination;
    }
    desktop?.addEventListener?.('change', () => { paint(); redraw?.(); });
    function sync(current, nextMode, line) {
      const main = document.querySelector('main.sand-chat:not([inert])');
      const header = main?.querySelector('.sand-chat-header__identity-row')?.parentElement;
      const host = header?.matches('.sand-chat-header') ? header : document.body;
      if (!host) return;
      if (owner !== current || host !== trigger.parentElement) dismiss();
      if (main !== activeMain) activeMain?.removeAttribute('data-zv-stage');
      activeMain = main;
      if (main && !main.hasAttribute('data-zv-stage')) main.setAttribute('data-zv-stage', '');
      if (trigger.parentElement !== host) host.append(trigger);
      owner = current;
      mode = nextMode;
      tide = line;
      if (trigger.dataset.state !== mode) trigger.dataset.state = mode;
      paint();
    }

    // Only the renderer knows whether a file is previewable. A grouped row can
    // start with the first file's ID and still contain a different file's button.
    function nativePreview(file) {
      if (!desktop?.matches || owner?.chatId !== file.chat_id || !activeMain?.isConnected ||
          activeMain !== document.querySelector('main.sand-chat:not([inert])')) return;
      const id = 'file-' + file.id; // outputGroups has restricted this to [\w-].
      const rows = activeMain.querySelectorAll('[data-row-key^="' + id + '@"], [data-entry-id="' + id + '"]');
      if (rows.length !== 1) return;
      const [row] = rows;
      if (row.dataset.rowKey && !new RegExp('^' + id + '@\\d+$').test(row.dataset.rowKey)) return;
      if (row.dataset.entryId && row.dataset.entryId !== id) return;
      const cards = row.querySelectorAll('article.sand-file-card');
      if (cards.length !== 1 || cards[0].closest('[data-row-key], [data-entry-id]') !== row) return;
      const titles = cards[0].querySelectorAll('button[type="button"] > bdi[title]');
      if (titles.length !== 1 || titles[0].title !== file.name) return;
      const control = titles[0].parentElement;
      if (control.disabled || !control.getClientRects().length ||
          control.checkVisibility?.({ visibilityProperty:true, opacityProperty:true }) === false ||
          control.closest('[hidden], [inert], [aria-hidden="true"], [aria-disabled="true"], .sand-attachment-group, [data-task-thread]')) return;
      return control;
    }

    function renderOutputs(groups, valid) {
      const focus = document.activeElement?.dataset;
      const previous = histories;
      histories = new Map();
      syncPreviews = [];
      let restoreFocus;
      resultList.replaceChildren();
      resultInfo.textContent = groups.length ? '' : '这里会收好这次对话交付的文件。';
      function bindDownload(item, file) {
        const current = () => valid() && resultList.contains(item);
        item.onclick = async () => {
          if (!current() || item.disabled) return;
          item.disabled = true;
          try {
            if (!await saveOutput(file)) throw new Error('unavailable');
            if (current()) resultInfo.textContent = '';
          } catch {
            if (current()) resultInfo.textContent = '没能下载，请重试。';
          } finally {
            item.disabled = false;
          }
        };
      }
      for (const { key, file, history } of groups) {
        function remember(el, action) {
          el.dataset.zvSeries = key;
          el.dataset.zvAction = action;
          if (focus?.zvSeries === key && (action === focus.zvAction || (!restoreFocus && action === 'save'))) restoreFocus = el;
          return el;
        }
        const label = node('span', '', file.name);
        label.dir = 'auto';
        if (!desktop?.matches) {
          const item = remember(button('', 'zv-output'), 'save');
          const action = file.revision > 1 ? '第 ' + file.revision + ' 版 · 下载' : '下载';
          item.append(label, node('small', '', action));
          item.title = file.name;
          bindDownload(item, file);
          resultList.append(item);
          continue;
        }
        function downloadButton(row) {
          const save = button('下载', 'zv-download');
          const version = revision(row) ? '第 ' + row.revision + ' 版' : '';
          save.setAttribute('aria-label', '下载' + version + ' ' + row.name);
          bindDownload(save, row);
          return save;
        }
        const card = node('article', 'zv-output');
        label.title = file.name;
        const info = node('div', 'zv-output-info');
        info.append(label);
        const meta = fileInfo(file);
        if (meta) info.append(node('small', '', meta));
        const actions = node('div', 'zv-output-actions');
        const save = remember(downloadButton(file), 'save');
        const note = node('small', 'zv-preview-note', '暂无法预览');
        actions.append(note, save);
        card.append(info, actions);
        resultList.append(card);
        let preview;
        // Virtual rows can mount or disappear while the tray is open. Never
        // read file bytes speculatively or use the card's download as a viewer.
        function updatePreview() {
          const target = nativePreview(file);
          if (target === preview?.target) return;
          const focused = actions.contains(document.activeElement);
          const keepSave = document.activeElement === save;
          if (!target) {
            actions.replaceChildren(note, save);
            preview = null;
            if (focused) save.focus({ preventScroll: true });
            return;
          }
          const open = remember(button('打开', 'zv-preview'), 'preview');
          open.setAttribute('aria-label', '打开 ' + file.name);
          open.onclick = () => {
            if (!valid() || !resultList.contains(open)) return;
            if (nativePreview(file) !== target) { updatePreview(); return; }
            dismiss();
            if (nativePreview(file) === target) target.click();
          };
          preview = { target, open };
          actions.replaceChildren(open, save);
          if (focused) (keepSave ? save : open).focus({ preventScroll: true });
        }
        syncPreviews.push(updatePreview);
        updatePreview();
        if (!history.length) continue;
        const details = node('details', 'zv-history');
        const title = remember(node('summary', '', '历史版本（' + history.length + '）'), 'history');
        const list = node('div', 'zv-versions');
        details.append(title, list);
        card.append(details);
        histories.set(key, details);
        details.ontoggle = () => {
          if (!details.open || list.children.length || !valid() || !resultList.contains(details)) return;
          for (const row of history) {
            const line = node('div');
            const name = node('span', '', row.name);
            name.title = row.name;
            name.dir = 'auto';
            line.append(node('small', '', '第 ' + row.revision + ' 版'), name, remember(downloadButton(row), 'old:' + row.id));
            list.append(line);
          }
        };
        if (previous.get(key)?.open) { details.open = true; details.ontoggle(); }
      }
      if (focus?.zvSeries) (restoreFocus || close).focus({ preventScroll: true });
    }

    async function loadFiles() {
      const ticket = generation;
      const read = ++readSequence;
      const chatId = owner?.chatId;
      const valid = () => ticket === generation && tray.open && owner?.chatId === chatId;
      outputs.hidden = !chatId;
      routines.hidden = !chatId;
      if (!chatId) return;
      if (!resultList.children.length) resultInfo.textContent = '正在读取…';
      try {
        const groups = outputGroups(await readOutputs(chatId), chatId);
        if (!valid() || read !== readSequence) return;
        redraw = () => { if (valid()) renderOutputs(groups, valid); };
        redraw();
      } catch {
        if (valid() && read === readSequence) resultInfo.textContent = '暂时读不到文件，稍后重新打开试试。';
      }
    }

    function refresh(current) {
      if (!tray.open || !current || owner !== current || pendingRefresh) return;
      // Batch deliveries in the same tick. This is event-driven, never a poll.
      const ticket = generation;
      pendingRefresh = true;
      queueMicrotask(() => {
        if (ticket !== generation || !tray.open || owner !== current) return;
        pendingRefresh = false;
        void loadFiles();
      });
    }

    trigger.onclick = () => {
      if (tray.open) return;
      other.open = false;
      tray.showModal();
      trigger.setAttribute('aria-expanded', 'true');
      paint();
      position();
      void loadFiles();
    };
    close.onclick = dismiss;
    tray.addEventListener('cancel', event => { event.preventDefault(); dismiss(); });
    tray.addEventListener('click', event => {
      if (event.target.closest('a')) { dismiss(); return; }
      if (event.target !== tray) return;
      const r = tray.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dismiss();
    });
    window.addEventListener('resize', position);
    routines.onclick = () => {
      if (!tray.open || !owner?.chatId) return;
      const id = owner.chatId;
      dismiss();
      openRoutines(id);
    };
    function goToRequest(target) {
      // Revalidate the exact owner and row, never substitute another pending decision.
      if (!target || target.owner !== owner || locate(target.id)?.row !== target.row) return;
      dismiss();
      // Navigate only: never click a card action, approve a request or resume a task.
      target.row.scrollIntoView({ block: 'center', behavior: 'instant' });
      if (!target.row.hasAttribute('tabindex')) {
        target.row.tabIndex = -1;
        target.row.addEventListener('blur', () => target.row.removeAttribute('tabindex'), { once: true });
      }
      target.row.focus({ preventScroll: true });
    }
    jump.onclick = () => { if (tray.open) goToRequest(destination); };
    return { sync, refresh };
  }

  if (typeof window !== 'undefined') window.ZivoraWorkspace = { mount };
  else if (typeof module !== 'undefined') module.exports = { recentOutputs, workSummary, mount };
})();
