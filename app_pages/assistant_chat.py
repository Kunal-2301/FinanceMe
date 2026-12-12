"""AI Assistant: chat about your finances. Provider, model and key are chosen in the sidebar."""

import os

import streamlit as st

import assistant

EXAMPLE_QUESTIONS = [
    "How much did I spend this month?",
    "Where does most of my money go?",
    "Compare this month with last month",
    "How can I save more?",
]


def ai_settings():
    """Sidebar controls. Returns (provider, model, api_key)."""
    st.header("AI settings")

    wanted = os.getenv("AI_PROVIDER", "").strip()
    if wanted and wanted.lower() not in assistant.PROVIDERS:
        st.warning(f"AI_PROVIDER in .env is “{wanted}”. Use claude, openai or gemini.")

    providers = list(assistant.PROVIDERS)
    provider = st.selectbox(
        "AI",
        providers,
        index=providers.index(assistant.default_provider()),
        format_func=lambda p: assistant.PROVIDERS[p]["name"],
        key="ai_provider",
        persist_state="session",  # keep the choice across pages
    )
    settings = assistant.PROVIDERS[provider]

    # Widget key includes the provider, so each one remembers its own model.
    default = assistant.default_model(provider)
    models = settings["models"] if default in settings["models"] else [default, *settings["models"]]
    model = st.selectbox(
        "Model",
        models,
        index=models.index(default),
        accept_new_options=True,
        help="The first one is the most capable. The others are faster and cheaper. "
             "You can also type the name of any other model from this company.",
        key=f"ai_model_{provider}",
        persist_state="session",
    )

    key_in_env = assistant.key_from_env(provider)
    api_key = st.text_input(
        "API key",
        type="password",
        placeholder="Using the key from .env" if key_in_env else "Paste your key here",
        help="Kept only in this browser tab, and forgotten when you close or refresh it. "
             "It's never saved to disk. To keep a key, put it in the .env file.",
        key=f"ai_key_{provider}",
        persist_state="session",
    )
    if api_key.strip():
        st.caption("✅ Using the key you pasted.")
    elif key_in_env:
        st.caption(f"✅ Using `{settings['key_name']}` from your .env file.")
    else:
        st.caption(f"No key yet. Get one at {settings['key_url']}")

    return provider, model or default, api_key


def show(text):
    # Escape "$" so Streamlit doesn't render text between two of them as LaTeX.
    st.markdown(text.replace("$", "\\$"))


with st.sidebar:
    provider, model, api_key = ai_settings()

st.title("🤖 AI Assistant")
st.caption("Ask anything about your income, spending and savings. "
           "The AI reads a summary of your transactions. It's not professional financial advice.")
st.caption(f"Answering with **{assistant.PROVIDERS[provider]['name']}** · `{model}`. "
           "Change it in the sidebar.")

if "messages" not in st.session_state:
    st.session_state.messages = []

question = st.chat_input("e.g. How much did I spend on food last month?", max_chars=1000)

if not st.session_state.messages:
    st.write("Try one of these:")
    for example in EXAMPLE_QUESTIONS:
        if st.button(example):
            question = example
elif st.button("New chat", icon="🧹"):
    st.session_state.messages = []
    st.rerun()

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        show(message["content"])

if question:
    history = list(st.session_state.messages)
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        show(question)

    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            reply = assistant.ask(question, history, provider, model, api_key)
        show(reply)
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()
