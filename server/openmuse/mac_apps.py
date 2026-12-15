"""Single-window, foreground-user-only Mac actions using DeepSeek Harness."""
import asyncio
import base64
import hashlib
import json
from typing import Literal

from work_agent_sdk import MediaPart, TextPart, ToolError, ToolResult, ToolResultMessage, tool
from work_agent_sdk.core.untrusted import wrap_external
from work_agent_sdk.host.screen.policy import ComputerPolicy, Tier, default_tier, matches
from work_agent_sdk.workspace.image_tool import shrink_image
from openmuse import mac_driver, policy
from openmuse.nodes import device_snapshot
from openmuse.state import app_state


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


async def check_access(ctx):
    db = app_state().db
    chat = db.chat(ctx.root_id)
    if (not mac_driver.installed() or ctx.parent_id or ctx.turn.source != "user" or not chat or chat.hidden
            or chat.member_ids or db.delegation_for_chat(ctx.root_id)):
        raise ToolError("仅支持本机个人对话。", code="app_unavailable")
    user = db.user(chat.user_id)
    if not user or not (await device_snapshot(user))["capabilities"]["apps"]:
        raise ToolError("本机应用操作已暂停。", code="app_disabled")
    return user


async def observe(driver, target):
    state = await driver.call("getState", **target, maxDepth=10, maxElements=180, showDiff=False, includeMenus=False)
    if state["windowId"] != target["windowId"] or "AXSecureTextField" in state["tree"]:
        raise ToolError("窗口已变化或涉及密码，请自行接管。", code="private_window")
    return state


@tool(description="操作已打开的本机 Mac 应用。先 observe 提供应用名或 bundle ID、任务原因 reason、必填窗口标题片段 window。只读选 mode=view，用户要求修改时首次观察就用 mode=edit。用户授权仅本轮一个窗口。后续用相同 app、mode、window 及最新 revision 和 element 调用 set_value 替换可编辑文本或 press 按控件。每次自动返回新状态。image 可选当前窗口截图。不可用于付款、发送、删除、登录或授权。", annotations={"interactive":True,"open_world":True})
async def mac_window(ctx, app: str, reason: str, window: str = "", mode: Literal["view","edit"] = "view",
                     action: Literal["observe","press","set_value"] = "observe", revision: str = "",
                     element: str = "", value: str = "", image: bool = False) -> ToolResult:
    user = await check_access(ctx)
    history = [m.data for m in await ctx.session.history() if isinstance(m, ToolResultMessage)
               and m.turn_id == ctx.turn_id and m.tool_name == "mac_window" and isinstance(m.data, dict)]
    if any(m.get("declined") for m in history):
        raise ToolError("本轮已拒绝授权。", code="app_declined")
    if not reason.strip() or not app.strip() or len(reason) > 220 or len(window) > 150 or len(app) > 120:
        raise ToolError("请简述目标窗口和使用原因。", code="invalid_arguments")
    try:
        async with mac_driver.MacDriver() as driver:
            info = await driver.call("getApp", selector=app)
            if not info.get("running"):
                raise ToolError("请用户先打开目标应用和窗口。", code="not_running")
            auth = info["authorization"]
            identity = {"id":info.get("bundleId"), "exe":auth["executablePath"], "name":auth["name"]}
            rules = ComputerPolicy.standard(deny=["com.apple.Passwords","com.apple.systempreferences","com.apple.SecurityAgent"])
            if (not identity["id"] or matches(identity, rules.deny) or
                    mode == "edit" and default_tier(rules, identity) != Tier.FULL):
                raise ToolError("此应用不支持所请求的操作权限。", code="app_denied")
            scope = digest([auth["id"], identity, info["pid"], window, mode])
            prior = next((m for m in reversed(history) if m.get("scope") == scope), None)
            if not prior:
                if not window.strip():
                    raise ToolError("请先明确目标窗口标题，避免误选其他文档。", code="window_required")
                if action != "observe":
                    raise ToolError("需要先观察当前窗口。", code="observe_first")
                tier = "查看、编辑文字和逐次确认按钮" if mode == "edit" else "查看"
                answer = await policy.bound_approval(ctx, user.id,
                    title=f"仅本次任务，允许{tier}？{identity['name']}（{identity['id']}） · {window or '唯一可见窗口'}。窗口内容可交给模型。{reason}",
                    detail={}, resource={"kind":"mac_window","scope":scope})
                if not answer.approved:
                    return ToolResult(content="用户已拒绝。", data={"declined":True})
            handle = info["appHandle"]
            windows = await driver.call("listWindows", appHandle=handle)
            chosen = [w for w in windows if (w.get("isOnScreen") or (window.strip() and w.get("onCurrentSpace")))
                      and window.casefold() in (w.get("title") or "").casefold()]
            if len(chosen) != 1:
                raise ToolError("没有唯一可见窗口，请明确标题或仅保留一个可见窗口。", code="ambiguous_window")
            target = dict(appHandle=handle, windowId=chosen[0]["windowId"])
            if prior and prior["window"] != target["windowId"]:
                raise ToolError("授权窗口已切换。请重新发起任务。", code="window_changed")
            state = await observe(driver, target)
            result = "已观察"
            if action != "observe":
                if mode != "edit" or not prior or not revision or prior["revision"] != revision:
                    raise ToolError("需要本轮编辑授权与最新 revision。", code="stale_action")
                selected = next((e for e in state["elements"] if e["elementId"] == element), None)
                if digest(state["tree"]) != revision:
                    result = "用户或应用已改变内容，未执行。请根据新状态重新判断。"
                elif not selected or selected.get("enabled") is False:
                    raise ToolError("该控件已不可用。", code="invalid_element")
                else:
                    args = dict(target, snapshotId=state["snapshotId"], elementId=element)
                    if action == "set_value":
                        if (state["truncated"] or len(state["tree"]) > 14000 or selected["role"] not in ("AXTextArea","AXTextField")
                                or not selected["valueWritable"] or not value.strip() or len(value)>16000):
                            raise ToolError("请选择完整可写的普通文本控件。", code="invalid_field")
                        method = "setValue"
                        args["value"] = value
                    else:
                        if "AXPress" not in selected["actions"]:
                            raise ToolError("该控件不支持按下。", code="invalid_button")
                        label = selected.get("title") or selected.get("description")
                        if not label:
                            raise ToolError("请用户自行操作无标签按钮。", code="no_label")
                        answer = await policy.bound_approval(ctx, user.id, title=f"在{identity['name']}中按下「{label}」？{reason}",
                            detail={}, resource={"kind":"mac_press","scope":scope,"revision":revision,"element":element})
                        if not answer.approved:
                            return ToolResult(content="用户拒绝操作。", data={"declined":True})
                        method = "invoke"
                    await check_access(ctx)
                    if ctx.recorded_step("dispatched"):
                        result = "上次操作可能已执行，仅读取现状。"
                    else:
                        await ctx.step("dispatched", lambda: True)
                        await driver.call(method, **args)
                        await asyncio.sleep(.18)
                        result = "已请求操作，以新状态核验"
                    state = await observe(driver, target)
                    if action == "set_value":
                        verified = any(e["elementId"] == element and e.get("value") == value for e in state["elements"])
                        result = "已读回核对文本一致，未核验磁盘保存" if verified else "读回未确认一致"
            rev = digest(state["tree"])
            parts = [TextPart(text=f"{result}。revision={rev}\n" + wrap_external("Mac window", state["tree"][:14000]))]
            if image and ctx.model.accepts("image"):
                shot = await driver.call("screenshot", **target)
                if shot["windowId"] == target["windowId"]:
                    pixels, _ = shrink_image(base64.b64decode(shot["data"]), 1600, 2000000)
                    parts.append(MediaPart.image_bytes(pixels))
            return ToolResult(content=parts, data={"scope":scope,"revision":rev,"window":target["windowId"]})
    except (mac_driver.NativeFailure, OSError, TimeoutError) as exc:
        code = str(exc) if isinstance(exc, mac_driver.NativeFailure) else type(exc).__name__
        raise ToolError(f"Mac 操作未确认，请检查应用与系统权限。{code}", code="mac_unavailable") from None
