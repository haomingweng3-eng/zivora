"""A decision surface backed by model-provided evidence, independent of the domain."""
from typing import Annotated
from pydantic import BaseModel, Field
from work_agent_sdk import CustomMessage, ToolError, tool


class Alternative(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    values: list[str] = Field(min_length=2, max_length=6)


@tool(description=(
    "Present an interactive comparison in the conversation. Prefer this when choosing between "
    "2–6 alternatives across multiple shared criteria. Use short values, one per criterion in order. "
    "Use the user's language. Include units. Do not make up prices, scores or evidence. "
    "The user can filter differences and quote a selection. Follow with a concise recommendation, "
    "without repeating the table. Skip if a short direct answer suffices."
))
async def compare_options(ctx, title: str, criteria: Annotated[list[str], Field(min_length=2, max_length=6)],
                          options: Annotated[list[Alternative], Field(min_length=2, max_length=6)]) -> str:
    if any(len(o.values) != len(criteria) for o in options) or len({o.name for o in options}) != len(options):
        raise ToolError("Each option needs a unique name and exactly one value per criterion.")
    data = dict(title=title, criteria=criteria, options=[o.model_dump() for o in options])
    summary = [title, " | ".join(criteria), *[o.name + " · " + " | ".join(o.values) for o in options]]
    await ctx.add_message(CustomMessage("openmuse.comparison", data=data, for_model="\n".join(summary)))
    return "Comparison displayed. No choice has been made yet."
