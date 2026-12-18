import asyncio
import json
import logging
import os
import secrets
import sys
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

from common.schemas import Offer
from orchestrator.guardrails import check_store_tool
from stores.catalog_data import STORES

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent.parent   # stores.server is found from here, whatever folder we start in
# The approval signing secret (D18): from .env if set, else a fresh random one for this run.
# It is handed to the store servers we start, so they can check the orchestrator's signatures.
if len(os.getenv("APPROVAL_SECRET", "")) < 32:            # none (or too short): make a strong one
    os.environ["APPROVAL_SECRET"] = secrets.token_hex(32)

async def call_tool(session, name, arguments):
    """Call one MCP tool and return its reply as a dictionary (or a list). Only allowlisted tools (M6)."""
    check_store_tool(name)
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

    def __init__(self, store, timeout=10, db_dir=None):
        self.store = store
        self.timeout = timeout
        self.db_dir = db_dir                  # None = the real store databases

    @asynccontextmanager
    async def open_session(self):
        """An initialized MCP session with this agent's store server; closed when the block ends."""
        env = {**get_default_environment(),                  # MCP's safe default, plus only what the store needs:
               "APPROVAL_SECRET": os.environ["APPROVAL_SECRET"]}   # to check approval signatures (D18)
        if self.db_dir is not None:
            env["STORE_DB_DIR"] = str(self.db_dir)
        params = StdioServerParameters(command=sys.executable, args=["-m", "stores.server", self.store],
                                      env=env, cwd=PROJECT_ROOT)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    async def get_product(self, product_id):
        """Fetch one product's details from this agent's store."""
        async with self.open_session() as session:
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
        async with self.open_session() as session:
            products = await call_tool(session, "search_products", {"query": item.query})
            offers = []
            for product in products:
                if not matches_attributes(product["attributes"], item.attributes):
                    continue
                offers.append(await self._quote(session, product, item.quantity))
            return offers

    async def requote(self, offer):
        """A fresh Offer for the same product and quantity, or None if the store can't quote it."""
        try:
            async with asyncio.timeout(self.timeout):
                return await self._requote(offer)
        except Exception:
            logger.exception("store %s failed to requote %s", self.store, offer.product_id)
            return None

    async def _requote(self, offer):
        """Look the product up again and quote it for the same quantity."""
        async with self.open_session() as session:
            product = await call_tool(session, "get_product_details", {"product_id": offer.product_id})
            if "error" in product:
                return None                        # product gone: fail closed
            return await self._quote(session, product, offer.quantity)

    async def authorize(self, offer, approval_token, payment_method="pm_card_visa"):
        """Reserve payment for one offer at this store: the checkout reply (an order), or {"error": ...}."""
        try:
            async with asyncio.timeout(self.timeout):
                return await self._authorize(offer, approval_token, payment_method)
        except Exception as error:
            logger.exception("store %s failed to authorize %s", self.store, offer.product_id)
            return {"error": f"Store {self.store.upper()} did not answer ({type(error).__name__})"}

    async def _authorize(self, offer, approval_token, payment_method):
        """Create a one-offer cart at the store and authorize exactly the approved total."""
        async with self.open_session() as session:
            line = {"product_id": offer.product_id, "quantity": offer.quantity}
            cart = await call_tool(session, "create_cart", {"items": [line]})
            if "error" in cart:
                return cart
            return await call_tool(session, "checkout", {
                "cart_id": cart["cart_id"],
                "approval_token": approval_token,
                "expected_total": str(offer.landed_cost),
                "payment_method": payment_method,
            })

    async def capture(self, order_id):
        """Take the reserved money for an order: the store's reply, or {"error": ...}."""
        return await self._order_call("capture_payment", order_id)

    async def cancel(self, order_id):
        """Release the reserved money for an order: the store's reply, or {"error": ...}."""
        return await self._order_call("cancel_payment", order_id)

    async def _order_call(self, tool, order_id):
        """Call one order tool (capture or cancel) with a timeout; never raise."""
        try:
            async with asyncio.timeout(self.timeout):
                async with self.open_session() as session:
                    return await call_tool(session, tool, {"order_id": order_id})
        except Exception as error:
            logger.exception("store %s failed to %s order %s", self.store, tool, order_id)
            return {"error": f"Store {self.store.upper()} did not answer ({type(error).__name__})"}

    async def _quote(self, session, product, quantity):
        """Ask the store for stock and shipping, and build one Offer for this product."""
        line = {"product_id": product["product_id"], "quantity": quantity}
        stock = await call_tool(session, "check_inventory", line)
        quote = await call_tool(session, "get_shipping_quote", {"items": [line]})
        return Offer(
            store=self.store,
            product_id=product["product_id"],
            name=product["name"],
            attributes=product["attributes"],
            unit_price=product["price"],
            quantity=quantity,
            shipping=quote["shipping"],
            tax=Decimal("0"),                          # tax, see D10
            delivery_date=quote["delivery_date"],
            in_stock=stock["available"],
        )

def create_agents():
    """One MerchantAgent per store in STORES."""
    return [MerchantAgent(store) for store in STORES]
