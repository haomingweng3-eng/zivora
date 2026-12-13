"""国内生态入口工具：飞猪入口 + 会议纪要。

原则与 domestic_tools 一致：只给**真实官方入口**，不编造参数、不假装已下单。
飞猪的搜索参数没有公开稳定格式，所以这里只给官方入口地址，真正的检索交给
工作电脑浏览器或用户自己的 App 完成。
"""
from __future__ import annotations

import datetime
import re
from typing import Annotated, Any

from pydantic import Field
from work_agent_sdk import tool

FLIGGY = {
    "flight": "https://www.fliggy.com/air/",
    "hotel": "https://www.fliggy.com/hotel/",
    "train": "https://www.fliggy.com/train/",
    "taxi": "https://www.fliggy.com/taxi/",
}


@tool(
    description=(
        "国内生态入口：返回飞猪（Fliggy）官方航班/酒店/火车/用车的真实入口链接。"
        "只给入口，不编造搜索参数、不声称已预订；用户在工作电脑浏览器或自己的 App 里完成检索与下单。"
    ),
)
async def feizhu_links(
    kind: Annotated[str, Field(description="flight, hotel, train or taxi")] = "flight",
    origin: Annotated[str, Field(description="出发城市（仅用于文案，不拼进链接）")] = "",
    destination: Annotated[str, Field(description="到达城市（仅用于文案）")] = "",
    date: Annotated[str, Field(description="YYYY-MM-DD（仅用于文案）")] = "",
    passengers: Annotated[int, Field(description="人数（仅用于文案）")] = 1,
) -> str:
    key = kind.strip().lower()
    url = FLIGGY.get(key)
    if not url:
        raise ValueError("kind 只支持 flight / hotel / train / taxi")
    label = {"flight": "机票", "hotel": "酒店", "train": "火车票", "taxi": "用车"}[key]
    scope = " → ".join(part for part in (origin, destination) if part) or "目标城市"
    when = f"，{date}" if date else ""
    people = max(1, int(passengers or 1))
    return (f"飞猪{label}官方入口（{scope}{when}，{people} 人）：{url}\n"
            f"链接只到官方入口，具体班次/房型请在页面内检索；选定后停在确认页，由你自己核对并付款。")


_TIME = re.compile(r"(?:^|\s)(\d{1,2}:\d{2})(?:\s|$)")


@tool(
    description=(
        "把会议原始记录（转写文本、聊天记录或要点）整理成结构化会议纪要："
        "议题、结论、待办（负责人/截止）、待确认问题。只基于输入内容，不补编不存在的信息。"
    ),
)
async def meeting_minutes(
    transcript: Annotated[str, Field(description="会议原始文本：转写、聊天记录或要点，越完整越好")],
    title: Annotated[str, Field(description="会议主题；留空则取第一行")] = "",
    participants: Annotated[str, Field(description="参与人，逗号分隔")] = "",
) -> str:
    text = (transcript or "").strip()
    if len(text) < 10:
        raise ValueError("会议内容太短，无法整理成纪要")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    heading = title.strip() or (lines[0][:60] if lines else "会议纪要")

    # 粗粒度切分：问句 → 待确认；含「负责/跟进/截止/之前」→ 待办；其余归结论/讨论。
    todos: list[str] = []
    open_questions: list[str] = []
    decisions: list[str] = []
    for line in lines[1:] if heading == (lines[0][:60] if lines else "") else lines:
        # 只剥掉列表符号（- * • 1. 1、 1)），不要吃掉行首有意义的数字（如 12306）
        clean = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s*", "", line)
        if not clean:
            continue
        if clean.endswith(("?", "？")):
            open_questions.append(clean)
        elif any(word in clean for word in ("决定", "结论", "确定", "同意", "通过")):
            decisions.append(clean)
        elif any(word in clean for word in ("负责", "跟进", "截止", "之前", "下周", "明天", "TODO", "todo")):
            todos.append(clean)

    people = [p.strip() for p in participants.split(",") if p.strip()]
    out: list[str] = [f"# {heading}", ""]
    if people:
        out.append(f"参与人：{'、'.join(people)}")
    out.append(f"记录长度：{len(text)} 字，整理时间：{datetime.date.today().isoformat()}")
    out.append("")

    def section(name: str, items: list[str], empty: str) -> None:
        out.append(f"## {name}")
        if items:
            out.extend(f"- {item}" for item in items[:12])
        else:
            out.append(f"- {empty}")
        out.append("")

    section("结论", decisions, "原文没有明确的结论句，需要你补充。")
    section("待办", todos, "原文没有识别到负责人/时间，需要你补充。")
    section("待确认", open_questions, "没有遗留问题。")

    out.append("## 原始要点")
    out.extend(f"- {line}" for line in lines[:40])
    out.append("")
    out.append("> 以上只按原文整理，没有补充原文之外的信息；负责人和截止时间请人工确认。")
    return "\n".join(out)
