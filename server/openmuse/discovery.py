"""Progressive tool disclosure for providers without native search."""
from work_agent_sdk.core.messages import ToolResultMessage
from work_agent_sdk.runtime.turn.catalog import schema_of
from work_agent_sdk.runtime.turn.tool_search import ToolSearch
from openmuse.api.connectors import tool_connector


def enabled(name, user):
    connector = tool_connector(name)
    return not connector or bool(user and user.settings.get(connector, True))


class Discovery:
    def __init__(self, groups):
        self.groups = groups
        self.names = {tool.name for tools in groups.values() for tool in tools}
        self.search = ToolSearch(self.candidates)
        self.search.description = (
            "Discover specialized tools by capability. Search in English or Chinese. "
            "Matching tools become callable on the next step. Available categories: "
            + " / ".join(groups)
        )

    async def candidates(self, ctx):
        from openmuse.agent import user_of
        user = await user_of(ctx)
        sources = []
        for label, tools in self.groups.items():
            schemas = [await schema_of(t, ctx) for t in tools
                       if enabled(t.name, user) and all(ctx.has_resource(r) for r in t.requires)]
            if schemas:
                sources.append((label, label, schemas))
        return sources, []

    def select(self, request, user):
        # Use the SDK's persisted search results, not process-local routing state.
        loaded = {name for m in request.messages if isinstance(m, ToolResultMessage)
                  and m.tool_name == self.search.name and not m.error for name in m.loaded_tools}
        request.tools = [t for t in request.tools if enabled(t["name"], user)
                         and (t["name"] not in self.names or t["name"] in loaded)]
