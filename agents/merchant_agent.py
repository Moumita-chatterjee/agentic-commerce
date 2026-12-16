import asyncio
import json
import logging
import sys
from decimal import Decimal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from common.schemas import Offer
from stores.catalog_data import STORES

logger = logging.getLogger(__name__)

async def call_tool(session, name, arguments):
    """Call one MCP tool and return its reply as a dictionary (or a list)."""
    result = await session.call_tool(name, arguments)
    if result.is_error:
        return {"error": result.content[0].text}
    if result.structured_content is not None:
        return result.structured_content["result"]
    return json.loads(result.content[0].text)

def matches_attributes(product_attributes, wanted):
    """True if the product has every wanted attribute with the same value."""
    for key, value in wanted.items():
        if product_attributes.get(key) != value:                      # if the product's value for this key is different from the wanted value
            return False
    return True

class MerchantAgent:
    """Talks to one store's MCP server and turns its data into offers."""

    def __init__(self, store, timeout =10):
        self.store = store
        self.timeout = timeout

    async def get_product(self, product_id):
        """Fetch one product's details from this agent's store."""
        params = StdioServerParameters(command=sys.executable, args=["-m", "stores.server",self.store])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await call_tool(session, "get_product_details", {"product_id": product_id})

    async def get_offers(self, item):                     
        """Return offers for one Item, or an empty list if the store fails."""
        try:
            async with asyncio.timeout(self.timeout):
                return await self._fetch_offers(item)
        except Exception as error:
            logger.exception("store %s failed", self.store)
            return []
    
    async def _fetch_offers(self, item):
        
        """Return offers from this store for one shopping Item."""
        params = StdioServerParameters(command=sys.executable, args=["-m", "stores.server", self.store])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                products = await call_tool(session, "search_products", {"query": item.query})
                offers = []                                   # ← NEW: empty list before the loop
                for product in products:
                    if not matches_attributes(product["attributes"], item.attributes):
                        continue
                    # 1. stock
                    stock = await call_tool(session, "check_inventory", {"product_id": product["product_id"], "quantity": item.quantity})
                    product["in_stock"] = stock["available"]

                     # 2. shipping
                    order_line = {"product_id": product["product_id"], "quantity": item.quantity}
                    quote = await call_tool(session, "get_shipping_quote", {"items": [order_line]})
                    product["shipping"] = quote["shipping"]
                    product["delivery_date"] = quote["delivery_date"]

                    # 3. build the offer
                    offers.append(Offer(                      # ← NEW: at the end of the loop body
                        store=self.store,
                        product_id=product["product_id"],
                        name=product["name"],
                        attributes=product["attributes"],
                        unit_price=product["price"],
                        quantity=item.quantity,
                        shipping=product["shipping"],
                        tax=Decimal("0"),                                  # tax, see D10
                        delivery_date=product["delivery_date"],
                        in_stock=product["in_stock"],
                    ))
                return offers

def create_agents():
    """One MerchantAgent per store in STORES."""
    return [MerchantAgent(store) for store in STORES]
