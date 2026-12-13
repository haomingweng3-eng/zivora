"""Authorization at the skill write boundary, not chat routing."""
import re

from work_agent_sdk import ToolError

from openmuse.memory_tools import _current_user_message


_TRANSIENT = re.compile(
    r"(?:仅限?|只(?:限|是|用于|在)?|限|就)(?:这|本)(?:一?次|回|轮)|(?:这|本)(?:次|回|轮)(?:只|仅|就)"
    r"|(?:只是|仅是|仅作|只是个|仅为)(?:一个)?(?:示例|例子|举例|演示)|仅供参考"
    r"|(?:别|不|勿|无需|禁止|取消|暂缓)[^，。；\n]{0,10}(?:存|记|学|更新|覆盖|修改|改动|改写|改.{0,6}技能)"
    r"|\b(?:(?:just|only) (?:this (?:once|time)|for now)|this time only|one[- ]off|just an example|"
    r"(?:do not|don['’]t|never|not|no) (?:\w+ ){0,3}(?:sav\w*|remember|learn|update|change|modify|overwrite|persist))\b",
    re.I,
)


def explicit_skill_request(text: str, name: str) -> bool:
    text = text.strip()
    if not text or _TRANSIENT.search(text) or "?" in text or "？" in text:
        return False
    # Match a direct command, not an example, forwarded quote or embedded command.
    command = re.split(r"[，,.。；;：:\n！!]", text, 1)[0].strip()
    title = re.escape(name.strip())
    if not title:
        return False
    skill = rf"(?:[「“《]?{title}[」”》]?(?:的)?)?技能"
    method = r"(?:流程|工作流|做法|方法|步骤)"
    subject = rf"(?:刚才的|上面的|这个|这套|这次的|该)?(?:{method}|{skill}|它)"
    return bool(re.fullmatch(
        rf"(?:请)?(?:帮我)?(?:"
        rf"(?:把|将)?(?:{subject})?(?:保存|存)(?:为|成|到)(?:一个|一项)?(?:新)?{skill}(?:库)?"
        rf"|(?:记住|保存|学习|学会|教你|教给你)(?:一项|一个|一套|这个|这套|刚才的)?(?:新)?(?:{method}|{skill})(?:下来)?"
        rf"|(?:更新|修改|覆盖)(?:这个|该)?{skill})"
        rf"|(?:please )?(?:"
        rf"(?:save|remember|learn) (?:(?:this|it|that|these steps|this workflow) as )?"
        rf"(?:(?:a|my|the|this|that|a new) )?(?:{title} )?(?:skill|workflow|procedure|process)"
        rf"|(?:update|modify) (?:(?:my|the|this|that) )?(?:{title} )?skill)",
        command, re.I,
    ))


async def require_skill_request(ctx, name: str) -> None:
    message = await _current_user_message(ctx) if ctx.turn_id else None
    if not message or not explicit_skill_request(message.text, name):
        raise ToolError(
            "没有本轮明确的技能保存授权，未写入。一次性调整只用于当前任务；"
            "如用户确实希望长期保留，请用户明确说明“保存为技能”及名称。",
            code="skill_save_not_authorized",
        )
