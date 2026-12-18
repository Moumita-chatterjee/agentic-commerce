"""Card details form for the web UI (D16, option B): Stripe Elements, so the card number never reaches our code.

The browser sends the card straight to Stripe and gets back tokens (pm_...); only the tokens come to Python.
"""

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def publishable_key() -> str:
    """The Stripe publishable key, only if it is a test key (the browser half of the sk_test_ key)."""
    key = os.getenv("STRIPE_PUBLISHABLE_KEY", "")
    if not key.startswith("pk_test_"):
        raise RuntimeError("STRIPE_PUBLISHABLE_KEY must be a Stripe test key (pk_test_...)")
    return key


HTML = """
<div class="card-form">
  <div class="card-box"></div>      <!-- Stripe draws its own secure card fields in here -->
  <div class="card-message"></div>  <!-- "Your card number is incomplete." etc. -->
  <button type="button" class="card-pay"></button>
</div>
"""

CSS = """
.card-form { max-width: 520px; }
.card-box { background: white; border: 1px solid #99D5CF; border-radius: 12px; padding: 14px 12px; }
.card-message { color: #B91C1C; font-size: 0.9rem; min-height: 1.4em; margin: 6px 2px; }
.card-pay { background: #0D9488; color: white; border: none; border-radius: 12px;
            padding: 9px 20px; font-size: 1rem; cursor: pointer; }
.card-pay:disabled { background: #94A3B8; cursor: wait; }
"""

JS = """
function loadStripe() {                                   // Stripe.js must come from js.stripe.com
  if (window.Stripe) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://js.stripe.com/v3/";
    script.onload = resolve;
    script.onerror = () => reject(new Error("Could not load Stripe. Check your internet connection."));
    document.head.appendChild(script);
  });
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const box = parentElement.querySelector(".card-box");
  const message = parentElement.querySelector(".card-message");
  const button = parentElement.querySelector(".card-pay");
  button.textContent = data.label;
  let card = null;

  loadStripe().then(() => {
    const stripe = Stripe(data.key);
    card = stripe.elements().create("card", { hidePostalCode: true });
    card.mount(box);
    card.on("change", (event) => { message.textContent = event.error ? event.error.message : ""; });

    button.onclick = async () => {
      button.disabled = true;
      message.textContent = "Checking the card with Stripe...";
      const tokens = {};
      for (const store of data.stores) {                  // one token per store (D15: each charges its own part)
        const { paymentMethod, error } = await stripe.createPaymentMethod({ type: "card", card });
        if (error) { message.textContent = error.message; button.disabled = false; return; }
        tokens[store] = paymentMethod.id;
      }
      message.textContent = "";
      setTriggerValue("tokens", tokens);                  // only the tokens go to Python, never the card number
    };
  }).catch((error) => { message.textContent = error.message; });

  return () => { if (card) card.destroy(); };             // clean up when Streamlit removes the form
}
"""

_card_form = st.components.v2.component("card_form", html=HTML, css=CSS, js=JS,
                                        isolate_styles=False)   # Stripe's fields don't work inside a shadow DOM


def card_form(stores, label, key="card_form"):
    """Stripe's card box. Returns {store: "pm_..."} on the run right after Pay, otherwise None."""
    result = _card_form(data={"key": publishable_key(), "stores": stores, "label": label},
                        key=key, on_tokens_change=lambda: None)
    return result.tokens
