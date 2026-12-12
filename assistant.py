"""Answers questions about your finances using Claude, OpenAI or Gemini through LangChain."""

import os
from datetime import date

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

import database
from helpers import CURRENCY_SYMBOL, money, this_month

# The first model in each list is the default.
PROVIDERS = {
    "claude": {
        "name": "Claude (Anthropic)",
        "langchain_name": "anthropic",
        "key_name": "ANTHROPIC_API_KEY",
        "key_url": "https://platform.claude.com/keys/api-keys",
        "models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
    },
    "openai": {
        "name": "GPT (OpenAI)",
        "langchain_name": "openai",
        "key_name": "OPENAI_API_KEY",
        "key_url": "https://platform.openai.com/api-keys",
        "models": ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna"],
        "extra_settings": {"use_responses_api": True},
    },
    "gemini": {
        "name": "Gemini (Google)",
        "langchain_name": "google_genai",
        "key_name": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/apikey",
        "models": ["gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen"],
    },
}
DEFAULT_PROVIDER = "claude"

# Generous, because reasoning models spend part of this budget on thinking.
MAX_REPLY_TOKENS = 16000
# Cap the prompt: only the newest transactions are sent. Monthly totals cover all months.
MAX_TRANSACTIONS_SENT = 300
MAX_HISTORY_MESSAGES = 20

INSTRUCTIONS = f"""You are a friendly money assistant built into a personal finance tracker.
You help the user understand their own income and spending.

Rules:
- Answer only from the user's data below. If the data doesn't contain the answer, say so plainly.
- For totals, prefer the pre-calculated MONTHLY TOTALS and SPENDING BY CATEGORY numbers.
  Only add up individual transactions when you have to, and do it carefully.
- Keep answers short and friendly: a few sentences or a short list.
- You can use simple Markdown: **bold** for key numbers and "-" bullet lists. No headings or tables.
- Show money like {CURRENCY_SYMBOL}1,250.50.
- You can share general money-saving tips, but you are not a licensed financial advisor,
  so don't recommend specific investments."""


def default_provider():
    """AI_PROVIDER from .env, falling back to Claude if empty or unknown."""
    provider = os.getenv("AI_PROVIDER", "").strip().lower()
    return provider if provider in PROVIDERS else DEFAULT_PROVIDER


def default_model(provider):
    """AI_MODEL applies only to the AI_PROVIDER; other providers use their first model."""
    model = os.getenv("AI_MODEL", "").strip()
    if model and provider == default_provider():
        return model
    return PROVIDERS[provider]["models"][0]


def key_from_env(provider):
    """The provider's API key from the environment, or ""."""
    return os.getenv(PROVIDERS[provider]["key_name"], "").strip()


def build_finance_summary(today=None):
    """Plain-text description of the user's finances, used as the model's context."""
    today = today or date.today()
    transactions = database.list_transactions()
    if not transactions:
        return f"Today is {today.isoformat()}. The user hasn't added any transactions yet."

    lines = [f"Today is {today.isoformat()}.", "", "MONTHLY TOTALS (exact, calculated by the app):"]
    months = database.monthly_totals()
    for m in months:
        lines.append(f"- {m['month']}: income {money(m['income'])}, "
                     f"expenses {money(m['expenses'])}, saved {money(m['saved'])}")

    lines += ["", "SPENDING BY CATEGORY (exact, last 3 months with data):"]
    for m in months[-3:]:
        categories = database.spending_by_category(m["month"])
        breakdown = ", ".join(f"{c['category']} {money(c['total'])}" for c in categories)
        lines.append(f"- {m['month']}: {breakdown or 'no expenses'}")

    recent = transactions[:MAX_TRANSACTIONS_SENT]
    lines += ["", f"TRANSACTIONS (the {len(recent)} most recent of {len(transactions)}, newest first):",
              "date | type | category | description | amount"]
    for t in recent:
        lines.append(f"{t['date']} | {t['type']} | {t['category']} | {t['description']} | {money(t['amount'])}")

    return "\n".join(lines)


def ask(question, history, provider=DEFAULT_PROVIDER, model="", api_key=""):
    """Answer `question`. history is [{"role": "user" | "assistant", "content": ...}].
    An api_key passed in (from the sidebar) takes priority over the one in .env."""
    settings = PROVIDERS[provider]
    model = model or default_model(provider)
    api_key = api_key.strip() or key_from_env(provider)
    if not api_key:
        return not_set_up_reply(provider)

    history = history[-MAX_HISTORY_MESSAGES:]
    while history and history[0]["role"] != "user":  # providers require the chat to start with a user turn
        history = history[1:]

    messages = [SystemMessage(INSTRUCTIONS + "\n\nTHE USER'S DATA:\n" + build_finance_summary())]
    for message in history:
        if message["role"] == "user":
            messages.append(HumanMessage(message["content"]))
        else:
            messages.append(AIMessage(message["content"]))
    messages.append(HumanMessage(question))

    try:
        chat_model = init_chat_model(
            model,
            model_provider=settings["langchain_name"],
            api_key=api_key,
            max_tokens=MAX_REPLY_TOKENS,
            **settings.get("extra_settings", {}),
        )
        response = chat_model.invoke(messages)
    except Exception as error:  # each provider SDK raises its own exception types
        return explain_error(error, provider, model)

    # .text joins the text blocks and skips thinking blocks.
    reply = response.text.strip()
    return reply or "Sorry, I didn't get an answer to that one. Try asking it a different way."


def explain_error(error, provider, model):
    """Map a provider error to a message the user can act on."""
    settings = PROVIDERS[provider]
    name = settings["name"]
    # Anthropic/OpenAI errors expose status_code; Google's exposes code on the wrapped __cause__.
    status = None
    for e in (error, error.__cause__):
        status = status or getattr(e, "status_code", None) or getattr(e, "code", None)

    if status in (401, 403) or "api key" in str(error).lower():
        return (f"{name} didn't accept the API key. Check the key you pasted in the sidebar, "
                f"or `{settings['key_name']}` in your `.env` file (then restart the app).")
    if status == 404:
        return f"{name} doesn't know a model called `{model}`. Pick another one in the sidebar."
    if status == 429:
        return (f"{name} says you've hit a limit: too many questions at once, or no credit left "
                f"on your account. Wait a minute and try again, or check your billing page.")
    if "connect" in type(error).__name__.lower():
        return f"I couldn't reach {name}. Check your internet connection and try again."
    return f"{name} returned an error: {str(error)[:300]}"


def not_set_up_reply(provider):
    """Reply used when no API key is configured: setup steps plus this month's totals."""
    settings = PROVIDERS[provider]
    s = database.get_summary(this_month())
    return (
        f"The AI isn't switched on yet. To use {settings['name']}:\n\n"
        f"1. Create an API key at {settings['key_url']}\n"
        f"2. Paste it into **API key** in the sidebar. Or, to keep it for next time, put it in "
        f"the `.env` file as `{settings['key_name']}=your-key` and restart the app.\n\n"
        f"Meanwhile, here's this month so far: income {money(s['income'])}, "
        f"expenses {money(s['expenses'])}, saved {money(s['saved'])}."
    )
