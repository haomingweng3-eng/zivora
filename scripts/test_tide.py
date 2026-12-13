"""Exercise the real Zivora renderer offline: python scripts/test_tide.py (Playwright + Chrome)."""
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
ORIGIN = "http://127.0.0.1:19829"  # Intercepted in memory; no server or account needed.
CHATS = [{"id": name, "bot_id": "bot_" + name, "title": title, "preview": "你好！",
          "activity": "idle", "updated_at": 1_700_000_000}
         for name, title in [("a", "沐海"), ("b", "海星")]]
IDLE = {"activity": "idle", "workers": [], "requests": []}
SSE = """
window.streams = new Map();
window.feed = (data, chat='a') => streams.get(chat).onmessage({data:JSON.stringify(data)});
window.EventSource = class {
  static OPEN = 1;
  constructor(url) {
    this.readyState = 1;
    const chat = new URL(url).pathname.split('/')[3];
    if (!chat) return;
    streams.set(chat, this);
    setTimeout(() => {
      if (this.readyState !== 1) return;
      this.onopen?.({});
      feed({type:'snapshot', activity:'idle', workers:[], requests:[],
        messages:[{id:'m', role:'assistant', status:'completed', text:'你好！', created_at:1700000000}]}, chat);
    }, 0);
  }
  close() {this.readyState = 2;}
};
"""


def exercise(page):
    state = dict(IDLE)
    fixtures = {
        "/api/auth/demo": {"token": "fixture"},
        "/api/me": {"user": {"id": "sample", "name": "小海", "email": "test@example.invalid"}},
        "/api/bots": {"bots": [{"id": c["bot_id"], "name": c["title"], "shape": "orb"} for c in CHATS]},
        "/api/chats": {"chats": CHATS}, "/api/library": {"artifacts": []},
        "/api/activity": {"scheduled": []}, "/api/connectors": {"connectors": []},
        "/api/routines": {"routines": []}, "/api/skills": {"skills": []},
    }

    def respond(route):
        url = route.request.url
        if not url.startswith(ORIGIN + "/"):
            return route.abort()
        path = unquote(urlsplit(url).path)
        if path.startswith("/api/control/status/"):
            return route.fulfill(json={"available": False, "browser": "unavailable"})
        if path.startswith("/api/"):
            return route.fulfill(json=state if path.endswith("/status") else fixtures.get(path, {}))
        file = (WEB / path.lstrip("/")).resolve()
        if file.is_dir():
            file = file / "index.html"
        if file.is_relative_to(WEB) and file.is_file():
            return route.fulfill(path=file)
        return route.fulfill(status=404)

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.add_init_script(SSE)
    page.goto(ORIGIN + "/")
    page.wait_for_function("window.orcaRenderer?.activeChat()?.id === 'a' && streams.has('a')")
    dock = page.locator("main.sand-chat .sand-chat-input-dock")
    shell = dock.locator(".sand-prompt-shell")
    tide = dock.locator(".zivora-tide")
    expect(shell).to_be_visible()
    expect(tide).to_be_hidden()
    work = page.locator('main[data-zv-stage] .sand-chat-header > #orca-tools')
    tray = page.locator('dialog#orca-dock')
    expect(work).to_have_count(1)
    expect(work).to_be_visible()
    fixtures["/api/library"]["artifacts"] = [
        {"id": "v1", "chat_id": "a", "series_id": "csv", "name": "初稿.csv", "revision": 1, "pinned": True},
        {"id": "v2", "chat_id": "a", "series_id": "csv", "name": "计划.csv", "revision": 2},
        {"id": "foreign", "chat_id": "b", "name": "别的对话.csv"},
    ]
    work.click()
    expect(tray).to_be_visible()
    expect(tray.locator('.zv-output')).to_have_count(1)
    expect(tray.locator('.zv-output')).to_contain_text('计划.csv')
    card = tray.locator("article.zv-output")
    expect(card.locator(".zv-output-info")).to_contain_text("第 2 版")
    # Neither native file row is in the initial snapshot. Don't offer a fake viewer.
    expect(card.locator(".zv-preview")).to_have_count(0)
    expect(card.locator(".zv-preview-note")).to_have_text("暂无法预览")
    expect(card.get_by_role("button", name="下载第 2 版 计划.csv")).to_be_visible()
    card.locator(".zv-history summary").press("Enter")
    expect(card.get_by_role("button", name="下载第 1 版 初稿.csv")).to_be_visible()
    expect(card).not_to_contain_text("别的对话.csv")
    assert tray.locator('#orca-settings-entry').evaluate('a => new URL(a.href).pathname') == '/grok/settings.html'
    page.keyboard.press("Escape")
    expect(tray).to_be_hidden()
    expect(work).to_be_focused()
    fixtures["/api/library"]["artifacts"] = []

    def feed(kind, **data):
        page.evaluate("event => feed(event)", {"type": kind, **data})

    feed("turn", state="running")
    expect(tide).to_have_attribute("data-mode", "working", timeout=1500)
    workers = [{"id": str(i), "agent": "workspace_worker", "activity": "running"} for i in range(12)]
    state.update(activity="running", workers=workers)
    feed("snapshot", messages=[], **state)
    expect(tide).to_have_count(1)
    expect(tide).to_contain_text("12")
    request = {"type": "AskUser", "id": "q1", "data": {"question": "PRIVATE", "options": [{"label": "好"}]}}
    feed("request", request=request)
    feed("thinking")  # Another worker may continue while a question is outstanding.
    expect(tide).to_have_attribute("data-mode", "waiting")
    expect(tide).not_to_contain_text("PRIVATE")
    avatar = page.locator(".sand-chat-header__avatar .sand-agent-avatar")
    expect(avatar).to_have_attribute("data-sea-state", "waiting", timeout=900)
    expect(tide.locator('[role="status"]')).to_contain_text("你")
    # Desktop only: the shortcut locates the request, never answers or opens its work tray.
    lookup = tide.get_by_role("button", name="查看请求")
    expect(lookup).to_be_visible()
    lookup.press("Enter")
    expect(tray).to_be_hidden()
    expect(tide).to_have_attribute("data-mode", "waiting")
    assert page.evaluate("""() => document.activeElement.matches(
        '[data-row-key^="q1@"], [data-entry-id="q1"]')""")
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 390, "height": 844})
    assert tide.evaluate("""e => e.getAnimations({subtree:true}).length === 0 &&
      e.scrollWidth <= e.clientWidth && getComputedStyle(e).pointerEvents === 'none' &&
      e.getBoundingClientRect().bottom <= document.querySelector('.sand-prompt-shell').getBoundingClientRect().top""")
    page.get_by_role("textbox", name="提示词").fill("我的改动")
    expect(shell).to_contain_text("我的改动")
    work.click()
    expect(tray.locator('.zv-progress')).to_contain_text("1 项等你处理")
    expect(tray).not_to_contain_text("PRIVATE")
    assert tray.evaluate("""e => {const r = e.getBoundingClientRect(); return r.left >= 0 &&
      r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight && e.scrollWidth <= e.clientWidth;}""")
    page.keyboard.press("Escape")
    expect(tray).to_be_hidden()
    expect(shell).to_contain_text("我的改动")
    feed("request_closed", id="q1")
    expect(tide).to_have_attribute("data-mode", "background")
    expect(tide).to_contain_text("12")
    for i, key in [(0, "task_id"), (1, "id")]:
        state.update(workers=workers[i + 1:])
        message = {"id": f"done{i}", "kind": "agent.result", "role": "custom",
                   "data": {key: str(i), "status": "completed", "text": "PRIVATE"}}
        # Check the event itself, before the later status poll can mask an ID mismatch.
        summary = tide.evaluate("(el, message) => {feed({type:'message', message}); return el.textContent}", message)
        assert str(11 - i) in summary and "PRIVATE" not in summary, summary
    state.update(IDLE)
    feed("snapshot", messages=[], **state)
    expect(tide).to_be_hidden()
    feed("turn", state="running")
    feed("turn", state="cancelled")
    expect(tide).to_be_hidden()
    feed("turn", state="running")
    feed("turn", state="completed")
    expect(tide).to_be_hidden()
    page.set_viewport_size({"width": 1280, "height": 800})
    feed("request", request=request)
    expect(tide).to_have_attribute("data-mode", "waiting")
    page.get_by_role("button", name="海星", exact=True).click()
    page.wait_for_function("orcaRenderer.activeChat()?.id === 'b' && streams.has('b')")
    expect(tide).to_be_hidden()
    page.evaluate("(request)=>feed({type:'request',request},'b')", request)
    expect(tide).to_have_attribute("data-mode", "waiting")
    page.evaluate("()=>{let s=streams.get('b');s.readyState=0;s.onerror({});}")
    expect(tide).to_be_hidden()
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        try:
            exercise(browser.new_page(viewport={"width": 1280, "height": 800}, service_workers="block"))
            print("PASS: Zivora tide + workspace · desktop/mobile renderer · offline event fixtures")
        finally:
            browser.close()
