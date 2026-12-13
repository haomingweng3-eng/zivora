"""Run a bounded read-only browser check through the paired work computer."""
import asyncio
import hashlib
import json
import logging
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

from work_agent_sdk import Reply, ScheduleService, UserMessage

from openmuse.memory_tools import CREDENTIAL
from openmuse.proactive import observe_page
from openmuse.state import app_state

WATCH_PREFIX = "[orca-watch] "
logger = logging.getLogger("openmuse")

WATCH_CONDITION = re.compile(r"(?:仅当|只有|当)?(?:页面)?(?:出现|包含)「([^」\n]{1,120})」(?:时)?(?:才|再)?(?:提醒|通知)")
WATCH_LINK = re.compile(r"https?://[^\s<>\]\[（）()，。；！？、]+", re.I)
FOLLOW_UP = re.compile(r"^\s*(?:(?:以后|之后|后续)[，, ]*)?(?:请|帮我)?(?:持续关注|持续跟进|持续盯着|盯着)")
WATCH_TOPIC = re.compile(r"事项「([^」\n]{1,60})」")
CONDITIONAL = re.compile(r"[才再就](?:提醒|通知)|仅当|只有")

_TIMESTAMP = re.compile(
    r"(?:(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日)[T ]?)?"
    r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:\s*(?:Z|UTC|GMT|[+-]\d{2}:?\d{2}))?",
    re.IGNORECASE,
)
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)
_DYNAMIC_ID = re.compile(
    r"""["']?(?:uuid|(?:x[-_ ]?)?request[-_ ]?id|trace[-_ ]?id|correlation[-_ ]?id)["']?"""
    r"""\s*[:=：]\s*["']?[a-z0-9_.:/+-]{6,}["']?,?""",
    re.IGNORECASE,
)


def _normalized_lines(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line or line in {"{", "}", "[", "]", "},", "],", "… (truncated)"}:
            continue
        if _TIMESTAMP.fullmatch(line) or _UUID.fullmatch(line) or _DYNAMIC_ID.fullmatch(line):
            continue
        lines.append(line)
    return lines


def _previous_snapshot(path: Path) -> tuple[list[str], list[list[str]]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        # An older snapshot contains only a digest. Rebuild its baseline silently.
        return [], []
    if not isinstance(data, dict):
        return [], []
    return data.get("lines", []), data.get("last_summary", [])


def _summarize_changes(before: list[str], after: list[str]) -> list[list[str]]:
    summary = []
    existing = set(before)
    seen = set()
    for operation, _, _, start, end in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if operation not in {"insert", "replace"}:
            continue
        label = "新增" if operation == "insert" else "更新为"
        for line in after[start:end]:
            if line in existing or line in seen:
                continue
            seen.add(line)
            summary.append([label, line if len(line) <= 150 else line[:149] + "…"])
            if len(summary) == 3:
                return summary
    return summary


def check_url(value: str) -> str:
    try:
        url = urlsplit(value.strip())
        valid = url.scheme in ("http", "https") and url.hostname and not (url.username or url.password)
        valid = valid and not url.query
        if valid:
            return url.geturl()
    except ValueError:
        pass
    raise ValueError("请输入不含凭据或查询参数的 HTTP(S) 网页地址。")


async def read_page(ctx, url: str) -> dict:
    browser = await ctx.resource("browser")
    context = await browser.browser_context()
    tab = await context.new_tab(browser.owner)
    try:
        await browser.perform("navigate", {"url": url, "tab_id": tab.id})
        return await browser.perform("get_page_text", {"tab_id": tab.id})
    finally:
        await tab.page.close()


def watch_links(text: str) -> list[str]:
    return list(dict.fromkeys(link.rstrip(",") for link in WATCH_LINK.findall(text)))


_PAGE = r"(?:网页|页面|官网|网站|公告|网址|链接)"
_PAGE_REF = re.compile(rf"(?:这页|(?:这[个条则]?|(?:上面|刚才)(?:的|那[个条则]?)?){_PAGE})")
_PAGE_LABEL = re.compile(rf"(?:{_PAGE_REF.pattern}|(?:这是|这个是|以下是)?{_PAGE}(?:地址|链接)?)")
_WATCH_FILTER = re.compile(WATCH_CONDITION.pattern + "我?")
_SEPARATORS = " \t\r\n，,。：:；;！!"


def _single_page(target: str) -> str | None:
    """A bare URL or a page label and URL, not a link embedded in another request."""
    links = watch_links(target)
    if len(links) != 1:
        return None
    before, _, after = target.partition(links[0])
    label = before.strip(_SEPARATORS)
    if after.strip(_SEPARATORS) or (label and not _PAGE_LABEL.fullmatch(label)):
        return None
    return links[0]


async def register_followup(ctx, user, message: UserMessage, timezone: str) -> Reply | None:
    text = message.text.strip()
    intent = FOLLOW_UP.match(text)
    if not intent:
        return None
    # This shortcut schedules real work. Defer to ordinary reasoning if any
    # instruction remains that the narrow page watcher cannot represent.
    target = WATCH_TOPIC.sub("", text[intent.end():], count=1)
    target = _WATCH_FILTER.sub("", target, count=1).strip(_SEPARATORS)
    if _PAGE_REF.fullmatch(target):
        # A repeated identical request may reuse its target. Never search past
        # another user turn for an unrelated URL.
        history = await ctx.session.history()
        target = next((m.text.strip() for m in reversed(history)
                       if isinstance(m, UserMessage) and m.id != message.id and m.text.strip() != text), "")
    link = _single_page(target)
    if not link:
        return None
    try:
        address = check_url(link)
    except ValueError as error:
        return Reply(str(error))
    if not user.settings.get("watch", True) or not user.settings.get("browser", True):
        return Reply("网页巡检或工作电脑当前已关闭。打开后，我才能持续关注这页。")
    condition = WATCH_CONDITION.search(text)
    phrase = " ".join(condition[1].split()) if condition else ""
    if not phrase and CONDITIONAL.search(text):
        return Reply("请告诉我网页上要找的具体文字，例如：出现「补录报名开放」再提醒。")
    topic = WATCH_TOPIC.search(text)
    name = " ".join(topic[1].split()) if topic else ""
    if CREDENTIAL.search(name) or CREDENTIAL.search(phrase) or watch_links(name + " " + phrase):
        return Reply("请用不含凭据或额外链接的事项名和提醒文字。")
    prompt = f"监控 {address}"
    if name:
        prompt += f" ，事项「{name}」"
    if phrase:
        prompt += f" ，出现「{phrase}」再提醒"
    job = await ctx.service(ScheduleService).create(ctx.root_id, prompt, every_minutes=15,
                                                    timezone=timezone, reuse_prompt=True,
                                                    check_immediately=True)
    subject = name or f"[这页]({address})"
    if job.paused:
        return Reply(f"{subject}的关注目前已暂停，可以在「详情」里的例行任务恢复。")
    criterion = f"出现「{phrase}」我会来告诉你" if phrase else "有实质更新我会来告诉你"
    return Reply(f"我会继续关注{subject}。先读一遍作对照，{criterion}。")


async def check_page(ctx, user, url: str, *, contains: str | None = None, topic: str | None = None) -> Reply:
    if not user or not user.settings.get("watch", True) or not user.settings.get("browser", True):
        return Reply("[quiet]")
    if urlsplit(url).hostname in ("mail.qq.com", "wx.mail.qq.com") and not user.settings.get("mail", True):
        return Reply("[quiet]")
    deadline = ctx.turn.metadata.get("deadline")
    timeout = min(25, deadline - time.time()) if deadline is not None else 25
    if timeout <= 0:
        return Reply("[quiet]")
    try:
        async with asyncio.timeout(timeout):
            handoff = app_state().browser_handoff
            await handoff.observe_plan(user.id, ctx.session_id)
            async with handoff.agent_action(user.id, ctx.session_id):
                result = await read_page(ctx, url)
    except Exception:
        logger.info("Routine browser check could not read the page", exc_info=True)
        return Reply("[quiet]")

    url_host = urlsplit(url).hostname
    actual = urlsplit(result.get("url") or url)
    if actual.hostname != url_host or re.search(r"(?:login|sign[/-]?in|captcha|passport)", actual.path, re.I):
        return Reply("[quiet]")
    text = result.get("text", "")
    if re.search(r"^(?:登录|登入|sign in|log in|access denied|请完成安全验证)\s*$", text[:800], re.I | re.M):
        if len(_normalized_lines(text)) < 12:
            return Reply("[quiet]")
    state = app_state()
    schedule_id = ctx.turn.metadata.get("schedule_id")
    key = hashlib.sha256(f"{user.id}:{ctx.root_id}:{schedule_id}:{url}".encode()).hexdigest()
    seed, _ = _previous_snapshot(state.settings.data_dir / "routine-snapshots" / key)
    observe_page(state.db, user, ctx.root_id, str(schedule_id), url, text, seed=seed,
                 timezone=state.settings.timezone, title=result.get("title") or "", contains=contains, topic=topic)
    return Reply("[quiet]")
