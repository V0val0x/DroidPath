"""Exception hierarchy for the DroidPath Python SDK."""

from __future__ import annotations


class DroidPathError(Exception):
    """Base class for every SDK-specific failure."""


class DroidPathConfigurationError(DroidPathError):
    """Raised when the client cannot locate or start ``droidpath-mcp``."""


class DroidPathConnectionError(DroidPathError):
    """Raised when the ``droidpath-mcp`` subprocess is gone or its pipes break."""


class DroidPathTimeout(DroidPathError):
    """Raised when a JSON-RPC request does not complete in time."""


class DroidPathRpcError(DroidPathError):
    """Raised when the server answers with a JSON-RPC ``error`` object."""

    def __init__(self, code: int, message: str, data: object = None) -> None:
        self.code = code
        self.message = message
        self.data = data
        super().__init__(f"JSON-RPC error {code}: {message}")


class DroidPathToolError(DroidPathError):
    """Raised when a tool result is flagged with ``isError: true``."""

    def __init__(self, tool_name: str, text: str) -> None:
        self.tool_name = tool_name
        self.text = text
        super().__init__(f"Tool {tool_name!r} failed: {text}")


class DroidPathProtocolError(DroidPathError):
    """Raised when the server emits malformed JSON-RPC on stdout."""
