// Add mobile shortcuts to the native conversation header and sidebar.
(() => {
  const viewport = matchMedia('(max-width: 640px)');
  const icons = {
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    library: '<path d="M4 7h16v13H4zM8 4h8m-7 9h6"/>',
    computer: '<rect x="3.5" y="4.5" width="17" height="12" rx="2"/><path d="M8 21h8m-4-4v4"/>',
  };
  let mountedHeader;
  let controls = [];
  let backdrop;
  let menu;
  let pendingTab;

  function iconButton(name, label, click) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'orca-phone-control orca-phone-' + name;
    button.setAttribute('aria-label', label);
    button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + icons[name] + '</svg>';
    button.addEventListener('click', click);
    return button;
  }

  function drawer(open) {
    document.documentElement.toggleAttribute('data-orca-drawer', open);
    if (backdrop) backdrop.hidden = !open;
    menu?.setAttribute('aria-expanded', String(open));
  }

  function chooseTab() {
    if (!pendingTab) return;
    const tab = [...document.querySelectorAll('button[role="tab"]')].find(button =>
      button.textContent.trim() === pendingTab && button.checkVisibility());
    if (tab) {
      pendingTab = null;
      tab.click();
    }
  }

  function openTab(name) {
    drawer(false);
    pendingTab = name;
    const identity = document.querySelector('[data-chat-identity-pill]');
    if (identity?.getAttribute('aria-expanded') !== 'true') identity?.click();
    chooseTab();
  }

  function remove() {
    drawer(false);
    controls.forEach(button => button.remove());
    controls = [];
    backdrop?.remove();
    backdrop = menu = mountedHeader = pendingTab = null;
  }

  function mount() {
    if (!viewport.matches) {
      if (mountedHeader) remove();
      return;
    }
    const header = document.querySelector('[data-chat-identity-pill]')?.closest('header');
    if (header && header !== mountedHeader) {
      remove();
      mountedHeader = header;
      menu = iconButton('menu', '打开对话列表', () =>
        drawer(!document.documentElement.hasAttribute('data-orca-drawer')));
      menu.setAttribute('aria-expanded', 'false');
      const sidebar = document.querySelector('[data-shell-region="sidebar"]');
      if (sidebar) {
        sidebar.id ||= 'orca-phone-sidebar';
        menu.setAttribute('aria-controls', sidebar.id);
      }
      controls = [
        menu, iconButton('library', '打开资料库', () => openTab('资料库')),
        iconButton('computer', '打开工作电脑', () => openTab('电脑')),
      ];
      header.append(...controls);
      backdrop = document.createElement('button');
      backdrop.type = 'button';
      backdrop.className = 'orca-phone-backdrop';
      backdrop.setAttribute('aria-label', '收起对话列表');
      backdrop.hidden = true;
      backdrop.addEventListener('click', () => drawer(false));
      document.body.append(backdrop);
    }
    chooseTab();
  }

  document.addEventListener('click', event => {
    if (viewport.matches && event.target.closest?.('[data-shell-region="sidebar"] button[aria-label]')) drawer(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && viewport.matches) drawer(false);
  });
  new MutationObserver(mount).observe(document.documentElement, { subtree: true, childList: true });
  viewport.addEventListener('change', mount);
})();
