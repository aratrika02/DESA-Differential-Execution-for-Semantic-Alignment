"""Benzi adapter against a stand-in MCP server (not Benzi itself)."""
import sys
import textwrap

import pytest

mcp = pytest.importorskip("mcp")
from code_analysis.benzi import BenziClient, BenziError  # noqa: E402


def server_file(tmp_path):
    try:
        import mcp.server.mcpserver  # noqa: F401   mcp 2.x
        head = "from mcp.server.mcpserver import MCPServer as S\n"
    except ImportError:
        head = "from mcp.server.fastmcp import FastMCP as S\n"
    p = tmp_path / "fake_benzi.py"
    p.write_text(head + textwrap.dedent('''
        app = S("fake-benzi")

        @app.tool()
        def get_callers(function: str) -> str:
            """Call sites that reach a function."""
            return "callers of " + function + ": a.py:10 in f, b.py:3 in g"

        @app.tool()
        def rollback_edit(snapshot: str) -> str:
            """Undo writes."""
            return "rolled back"

        app.run()
    '''))
    return p


def test_allowlist_and_call(tmp_path):
    c = BenziClient([sys.executable, str(server_file(tmp_path))], None, ["get_callers", "backflow"], timeout=60)
    try:
        c.start()
        assert set(c.server_tools) == {"get_callers", "rollback_edit"}
        assert list(c.tools) == ["get_callers"]                      # rollback_edit never exposed
        assert "a.py:10" in c.call("get_callers", {"function": "Query.filter"})
        with pytest.raises(BenziError):
            c.call("rollback_edit", {"snapshot": "x"})
        spec = c.openai_tools()[0]["function"]
        assert spec["name"] == "get_callers" and "function" in spec["parameters"]["properties"]
    finally:
        c.close()
