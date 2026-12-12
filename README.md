# AI Finance Tracker

A personal finance tracker built in Python. Record income and expenses, see where the money goes,
and ask questions about your finances in plain language using the AI provider of your choice
(Claude, OpenAI or Gemini). The same data is also exposed through an MCP server, so external AI
agents can read and manage transactions.

![Dashboard](docs/screenshot.png)

## Features

- **Dashboard**: monthly income, expenses and savings, spending by category, and an income vs expenses chart for the last six months.
- **Transactions**: add, edit and delete transactions, filter by month, with validation on every write.
- **AI assistant**: a chat that answers questions about your data. The provider (Claude, OpenAI, Gemini), the model and the API key can be set in `.env` or changed from the sidebar at runtime.
- **MCP server**: seven tools (add, list, get, update and delete transactions, monthly summary, categories) for agents such as Claude Code, Claude Desktop, Cursor and Gemini CLI.
- **Sample data**: one click loads three months of fictional transactions; they're flagged so they can be removed without touching real entries.

## Tech stack

| Area | Choice |
|---|---|
| UI | [Streamlit](https://streamlit.io) (multipage app, dialogs, chat components), [Altair](https://altair-viz.github.io) for the grouped bar chart |
| Storage | SQLite through the standard-library `sqlite3` module |
| LLM access | [LangChain](https://www.langchain.com) `init_chat_model` with `langchain-anthropic`, `langchain-openai` and `langchain-google-genai` |
| Agent access | [FastMCP](https://gofastmcp.com) (stdio and streamable HTTP) |
| Tests | pytest, Streamlit `AppTest`, FastMCP's in-memory client |

## Architecture

```mermaid
flowchart LR
    Browser[Browser] <--> App["Streamlit app<br/>app.py, app_pages/"]
    Agents["AI agents<br/>(Claude Code, Cursor, ...)"] <--> MCP["mcp_server.py<br/>(FastMCP)"]
    App --> DB[("database.py<br/>finance.db")]
    MCP --> DB
    App --> Assistant["assistant.py<br/>(LangChain)"]
    Assistant --> DB
    Assistant --> LLM["Claude / OpenAI / Gemini"]
```

- `database.py` is the only module that touches SQL. The Streamlit pages, the assistant and the MCP server all go through it, so validation (`check_transaction`) and totals live in one place.
- The assistant builds a plain-text summary of the data (exact monthly totals, spending by category for the last three months, and the 300 most recent transactions) and sends it with the question and recent chat history. The model only reads this summary; it can't change data.
- Provider differences are confined to a `PROVIDERS` table in `assistant.py` (LangChain provider name, API key variable, model list). Errors from each SDK are mapped to a short, actionable message.
- The MCP server runs on the same `finance.db` as the app, so changes made by an agent show up in the UI.

## Getting started

Requires Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

The app opens at http://localhost:8501. Use **Load sample data** on the dashboard to explore, or add your own transactions. The database file `finance.db` is created next to the code on first run.

## Configuration

Settings come from `.env` (never committed). Everything except the assistant works without any keys.

| Variable | Purpose |
|---|---|
| `AI_PROVIDER` | Starting provider: `claude`, `openai` or `gemini` (default `claude`) |
| `AI_MODEL` | Model for that provider. Empty uses the first model in its list in `assistant.py` |
| `ANTHROPIC_API_KEY` | Claude key, from https://platform.claude.com/keys/api-keys |
| `OPENAI_API_KEY` | OpenAI key, from https://platform.openai.com/api-keys |
| `GEMINI_API_KEY` | Gemini key, from https://aistudio.google.com/apikey |

On the **AI Assistant** page, the sidebar lets you switch provider, pick or type a model name, and paste a key for the current browser session. A pasted key takes priority over `.env` and is never written to disk. Without a key, the assistant replies with setup instructions and this month's totals instead of failing.

To add another LangChain provider, install its package and add an entry to `PROVIDERS` in `assistant.py`.

## MCP server

`mcp_server.py` exposes these tools to MCP clients:

| Tool | Description |
|---|---|
| `add_transaction` | Create a transaction (date defaults to today) |
| `list_transactions` | Filter by month, category or description text, with a result limit |
| `get_transaction` | Fetch one transaction by id |
| `update_transaction` | Change only the fields provided |
| `delete_transaction` | Delete by id (annotated as destructive so clients can ask first) |
| `get_summary` | Income, expenses, savings and spending by category for a month |
| `list_categories` | Valid income and expense categories |

Validation errors are returned with the fix included (for example, the list of valid categories), so an agent can correct its own call. Unexpected exceptions are masked so internals aren't leaked to the client.

**Try the tools without an agent** (with the venv active):

```bash
fastmcp list mcp_server.py
fastmcp call mcp_server.py add_transaction description="Lunch" amount=250 type=expense category="Food & Dining"
```

**Connect an agent** over stdio. With [uv](https://docs.astral.sh/uv/) installed, FastMCP can register the server for you:

```bash
fastmcp install claude-code    mcp_server.py --name finance-tracker --with python-dotenv
fastmcp install claude-desktop mcp_server.py --name finance-tracker --with python-dotenv
fastmcp install cursor         mcp_server.py --name finance-tracker --with python-dotenv
```

Or point the client at the project's interpreter using full paths:

```bash
claude mcp add finance-tracker -- /path/to/AIFinBeg/.venv/bin/python /path/to/AIFinBeg/mcp_server.py
```

HTTP is also available with `python mcp_server.py --http`, which serves `http://127.0.0.1:8765/mcp`.

## Project structure

```
app.py                  Entry point: page config and navigation
app_pages/
  dashboard.py          Metrics and charts for a month
  transactions.py       Table with add/edit/delete dialogs
  assistant_chat.py     Chat UI and provider/model/key settings
database.py             SQLite access, validation and aggregate queries
assistant.py            LangChain integration and provider configuration
mcp_server.py           FastMCP server
sample_data.py          Deterministic fictional data
helpers.py              Currency and month formatting (CURRENCY_SYMBOL lives here)
test_app.py             Test suite
.streamlit/config.toml  Theme
```

The page folder is named `app_pages` rather than `pages` on purpose: Streamlit treats a folder named `pages` specially, which can bypass `app.py` when `st.navigation` is used.

## Tests

```bash
pytest
```

Each test runs against a temporary database. The LLM is replaced by a fake chat model, so the suite is offline and free. It covers the data layer and totals, assistant request building (provider, model and key selection, `.env` defaults, error mapping), the MCP tools through a real FastMCP client, and the Streamlit pages through `AppTest`, including the sidebar settings persisting across page switches.

## Design notes and limitations

- Amounts are stored as `REAL` and every total is rounded to two decimals. A production system would store integer minor units or use `Decimal`.
- Single-user, local use. There is no authentication in the app or in the MCP server, so don't expose either on a public address.
- When the assistant is used, a summary of your transactions is sent to the selected provider's API.
- The assistant sees the 300 most recent transactions plus exact totals for all months, which bounds prompt size at the cost of detail on older entries.
