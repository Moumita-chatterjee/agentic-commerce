import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def call_tool(session, name, arguments):
    """Call one MCP tool and return its reply as a dictionary (or a list)."""
    result = await session.call_tool(name, arguments)
    if result.is_error:
        return {"error": result.content[0].text}
    if result.structured_content is not None:
        return result.structured_content["result"]
    return json.loads(result.content[0].text)

class MerchantAgent:
    """Talks to one store's MCP server and turns its data into offers."""

    def __init__(self, store):
        self.store = store

    async def get_product(self, product_id):
        """Fetch one product's details from this agent's store."""
        params = StdioServerParameters(command=sys.executable, args=["-m", "stores.server",self.store])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await call_tool(session, "get_product_details", {"product_id": product_id})
