"""Launch the pinned upstream MCP with this app's small local FIT extension.

The extension wraps the upstream activity-analysis tool registrar for the one
SHA pinned in ``pyproject.toml``. It adds a tool to the same FastMCP server and
uses the same authenticated Garmin client; no upstream source files are copied
or changed.
"""

from garmin_mcp import activity_analysis, main

from .connectiq_fit import register_tools as register_fit_tools


_upstream_register_tools = activity_analysis.register_tools


def _register_tools(app):
    app = _upstream_register_tools(app)
    return register_fit_tools(app, activity_analysis)


activity_analysis.register_tools = _register_tools


if __name__ == "__main__":
    main()
