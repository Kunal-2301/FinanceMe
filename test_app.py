"""Tests. Each one gets a temporary database and a fake AI, so they run offline: `pytest`."""

import asyncio

import pytest
from fastmcp import Client
from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

import assistant
import database
import mcp_server

LUNCH = {"date": "2026-11-05", "description": "Lunch", "amount": 250, "type": "expense", "category": "Food & Dining"}
SALARY = {"date": "2026-11-01", "description": "Salary", "amount": 50000, "type": "income", "category": "Salary"}
AI_SETTINGS = ["AI_PROVIDER", "AI_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"]


@pytest.fixture(autouse=True)
def empty_database(tmp_path, monkeypatch):
    """Every test gets its own empty database."""
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    database.create_tables()
    # Keep the developer's real .env settings out of the tests.
    for name in AI_SETTINGS:
        monkeypatch.setenv(name, "")


class FakeAI:
    """Stands in for init_chat_model(): records how it was created and what it was sent."""

    last = None

    def __init__(self, model, **settings):
        self.model = model
        self.settings = settings
        self.messages = None
        FakeAI.last = self

    def invoke(self, messages):
        self.messages = messages
        return AIMessage("You spent ₹250.00.")


@pytest.fixture
def fake_ai(monkeypatch):
    FakeAI.last = None
    monkeypatch.setattr(assistant, "init_chat_model", FakeAI)
    return FakeAI


def test_add_update_and_delete():
    saved = database.add_transaction(LUNCH)
    assert saved["id"] == 1
    assert database.list_transactions()[0]["description"] == "Lunch"

    updated = database.update_transaction(saved["id"], {**LUNCH, "amount": 300})
    assert updated["amount"] == 300

    assert database.delete_transaction(saved["id"]) is True
    assert database.list_transactions() == []
    assert database.delete_transaction(saved["id"]) is False  # already gone


def test_bad_transactions_are_caught():
    assert database.check_transaction(LUNCH) is None  # None means "all good"
    assert database.check_transaction({**LUNCH, "amount": 0}) == "Enter an amount greater than 0."
    assert database.check_transaction({**LUNCH, "amount": None}) == "Enter an amount greater than 0."
    assert database.check_transaction({**LUNCH, "description": "   "}) == "Add a short description."
    # "Salary" is an income category, not an expense one
    assert database.check_transaction({**LUNCH, "category": "Salary"}) == "Pick a category."


def test_month_filter():
    database.add_transaction(LUNCH)
    database.add_transaction({**LUNCH, "date": "2026-10-20"})
    assert len(database.list_transactions("2026-11")) == 1
    assert len(database.list_transactions()) == 2
    assert database.months_with_data() == ["2026-11", "2026-10"]


def test_summary_adds_up_correctly():
    database.add_transaction(SALARY)
    database.add_transaction(LUNCH)
    database.add_transaction({**LUNCH, "amount": 0.1})
    database.add_transaction({**LUNCH, "amount": 0.2, "category": "Transport"})

    summary = database.get_summary("2026-11")
    assert summary["income"] == 50000
    assert summary["expenses"] == 250.3  # not 250.30000000000001
    assert summary["saved"] == 49749.7
    assert summary["spending_by_category"][0] == {"category": "Food & Dining", "total": 250.1}

    empty_month = database.get_summary("2026-12")
    assert empty_month["expenses"] == 0
    assert empty_month["balance"] == 49749.7  # the all-time balance still counts


def test_removing_sample_data_keeps_your_own():
    database.add_transactions([LUNCH, SALARY], is_sample=True)
    database.add_transaction({**LUNCH, "description": "My real lunch"})
    database.delete_sample_data()
    assert [t["description"] for t in database.list_transactions()] == ["My real lunch"]


def test_assistant_sends_your_data_and_question_to_the_ai(fake_ai, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-from-env")
    database.add_transaction(LUNCH)
    history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello!"}]

    reply = assistant.ask("How much did I spend?", history)

    assert reply == "You spent ₹250.00."
    ai = fake_ai.last
    assert ai.model == "claude-opus-5-5"  # Claude is the default
    assert ai.settings["model_provider"] == "anthropic"
    assert ai.settings["api_key"] == "key-from-env"
    system, *chat = ai.messages
    assert "2026-11: income ₹0.00, expenses ₹250.00" in system.content
    assert [(m.type, m.content) for m in chat] == [("human", "Hi"), ("ai", "Hello!"), ("human", "How much did I spend?")]


def test_you_can_pick_the_ai_model_and_key(fake_ai, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key-from-env")

    assistant.ask("Hi", [], provider="gemini", model="gemini-4-neon", api_key=" pasted-key ")

    ai = fake_ai.last
    assert ai.settings["model_provider"] == "google_genai"
    assert ai.model == "gemini-4-neon"
    assert ai.settings["api_key"] == "pasted-key"  # a pasted key wins over .env (spaces trimmed)


def test_env_file_picks_the_starting_ai_and_model(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "OpenAI")
    monkeypatch.setenv("AI_MODEL", "gpt-6-luna")
    assert assistant.default_provider() == "openai"
    assert assistant.default_model("openai") == "gpt-6-luna"
    assert assistant.default_model("claude") == "claude-opus-5-5"  # AI_MODEL is only for AI_PROVIDER

    monkeypatch.setenv("AI_PROVIDER", "chatgpt")  # a typo or unknown name falls back to Claude
    assert assistant.default_provider() == "claude"


def test_assistant_explains_setup_when_there_is_no_api_key(fake_ai):
    reply = assistant.ask("Hi", [], provider="openai")
    assert "isn't switched on" in reply
    assert "OPENAI_API_KEY" in reply
    assert fake_ai.last is None  # no AI was called


def test_ai_errors_become_friendly_messages(monkeypatch):
    class Rejected(Exception):
        status_code = 401

    class UnknownModel(Exception):
        status_code = 404

    for error, message in [(Rejected, "didn't accept the API key"), (UnknownModel, "doesn't know a model called `gpt-7`")]:
        def broken_ai(*args, **kwargs):
            raise error("something went wrong")

        monkeypatch.setattr(assistant, "init_chat_model", broken_ai)
        assert message in assistant.ask("Hi", [], provider="openai", model="gpt-7", api_key="some-key")


LUNCH_TOOL_ARGS = {"description": "Lunch", "amount": 250, "type": "expense", "category": "Food & Dining", "date": "2026-11-05"}


def call_tool(name, arguments):
    """Call a tool through an in-memory FastMCP client."""
    async def run():
        async with Client(mcp_server.mcp) as client:
            return await client.call_tool(name, arguments, raise_on_error=False)
    return asyncio.run(run())


def test_agent_can_add_list_update_and_delete():
    added = call_tool("add_transaction", LUNCH_TOOL_ARGS).data
    assert added["id"] == 1
    assert "is_sample" not in added

    # shared with the Streamlit app
    assert database.list_transactions()[0]["description"] == "Lunch"

    assert call_tool("list_transactions", {"month": "2026-11", "search": "lun"}).data["total_matches"] == 1
    assert call_tool("list_transactions", {"month": "2026-10"}).data["transactions"] == []
    assert call_tool("get_summary", {"month": "2026-11"}).data["expenses"] == 250

    # only the fields passed in change
    changed = call_tool("update_transaction", {"transaction_id": 1, "amount": 300}).data
    assert (changed["amount"], changed["description"], changed["date"]) == (300, "Lunch", "2026-11-05")

    assert call_tool("delete_transaction", {"transaction_id": 1}).data["deleted"]["description"] == "Lunch"
    assert database.list_transactions() == []


def test_agent_gets_todays_date_when_it_leaves_the_date_out():
    coffee = {"description": "Coffee", "amount": 4, "type": "expense", "category": "Food & Dining"}
    assert call_tool("add_transaction", coffee).data["date"] == mcp_server.today()


def test_agent_mistakes_come_back_with_a_fix_it_can_use():
    cases = [  # (tool, what the agent sent, what the reply must say)
        ("add_transaction", {**LUNCH_TOOL_ARGS, "category": "Salary"}, "Valid expense categories:"),
        ("add_transaction", {**LUNCH_TOOL_ARGS, "amount": -5}, "greater than 0"),
        ("add_transaction", {**LUNCH_TOOL_ARGS, "date": "11/05/2026"}, "YYYY-MM-DD"),
        ("add_transaction", {**LUNCH_TOOL_ARGS, "type": "refund"}, "'income' or 'expense'"),
        ("list_transactions", {"month": "nov"}, "YYYY-MM"),
        ("delete_transaction", {"transaction_id": 99}, "no transaction with id 99"),
    ]
    for tool, arguments, expected in cases:
        result = call_tool(tool, arguments)
        assert result.is_error and expected in result.content[0].text, (tool, result.content[0].text)
    assert database.list_transactions() == []  # none of the mistakes were saved


def test_changing_the_type_needs_a_matching_category():
    call_tool("add_transaction", LUNCH_TOOL_ARGS)
    result = call_tool("update_transaction", {"transaction_id": 1, "type": "income"})
    assert result.is_error and "Valid income categories" in result.content[0].text
    assert database.get_transaction(1)["type"] == "expense"  # unchanged

    assert not call_tool("update_transaction", {"transaction_id": 1, "type": "income", "category": "Freelance"}).is_error


def test_unexpected_crashes_dont_leak_details_to_the_agent(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("disk error in /Users/someone/private/finance.db")

    monkeypatch.setattr(database, "list_transactions", broken)
    result = call_tool("list_transactions", {})
    assert result.is_error
    assert "/Users/someone" not in result.content[0].text  # mask_error_details=True at work


def test_delete_is_marked_as_destructive_so_agent_apps_can_ask_you_first():
    async def run():
        async with Client(mcp_server.mcp) as client:
            return {tool.name: tool.annotations for tool in await client.list_tools()}
    tools = asyncio.run(run())
    assert set(tools) == {"list_categories", "list_transactions", "get_transaction", "add_transaction",
                          "update_transaction", "delete_transaction", "get_summary"}
    assert tools["delete_transaction"].destructive_hint is True
    assert tools["list_transactions"].read_only_hint is True


def test_every_page_opens_with_and_without_data():
    app = AppTest.from_file("app.py").run()
    assert not app.exception
    assert app.title[0].value == "📊 Dashboard"

    app.button[0].click().run()  # "Load sample data"
    assert not app.exception
    assert app.metric[0].label == "Income"

    for page in ("app_pages/transactions.py", "app_pages/assistant_chat.py", "app_pages/dashboard.py"):
        app.switch_page(page).run()
        assert not app.exception, page


def test_chat_shows_the_answer(fake_ai, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key-from-env")
    app = AppTest.from_file("app.py")
    app.switch_page("app_pages/assistant_chat.py").run()

    app.chat_input[0].set_value("How much did I spend?").run()

    assert not app.exception
    assert [m.markdown[0].value for m in app.chat_message] == ["How much did I spend?", "You spent ₹250.00."]


def test_pick_the_ai_in_the_sidebar(fake_ai):
    app = AppTest.from_file("app.py")
    app.switch_page("app_pages/assistant_chat.py").run()

    app.selectbox(key="ai_provider").select("gemini").run()
    app.selectbox(key="ai_model_gemini").select("gemini-4-hydrogen").run()
    app.text_input(key="ai_key_gemini").input("pasted-key").run()
    app.chat_input[0].set_value("Hi").run()

    assert not app.exception
    ai = fake_ai.last
    assert (ai.settings["model_provider"], ai.model, ai.settings["api_key"]) == ("google_genai", "gemini-4-hydrogen", "pasted-key")

    # still selected after visiting another page
    app.switch_page("app_pages/dashboard.py").run()
    app.switch_page("app_pages/assistant_chat.py").run()
    assert app.selectbox(key="ai_provider").value == "gemini"
    assert app.selectbox(key="ai_model_gemini").value == "gemini-4-hydrogen"
