"""MCP server (``/mcp``) exposing the catalog to the Hermes agent.

The endpoint is bearer-token only (no cookies: an agent never has a browser
session) and every tool and resource is bound to an API scope.

- ``auth``: the ASGI middleware that authenticates and enforces scopes per
  JSON-RPC method, and ``current_auth()`` used by the tools themselves.
- ``tools_read`` / ``tools_write``: the tools. Writes never publish anything
  directly: they create ``SourceSubmission`` rows for an administrator to
  review (the two documented exceptions touch one source row at most).
- ``resources``: four JSON resources (stats, category tree, pending
  submissions, recent changes).
- ``server``: assembles the ``FastMCP`` instance, the scope tables and the
  authorization middleware (scopes plus the ``hermes_write_enabled`` kill
  switch).
"""
