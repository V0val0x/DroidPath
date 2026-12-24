"""Typed result models returned by :class:`droidpath.DroidPathClient`."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union
from urllib.parse import urlparse

from .errors import DroidPathProtocolError, DroidPathToolError

JsonData = Union[Dict[str, Any], List[Any], str, int, float, bool, None]


@dataclass(frozen=True)
class ImageContent:
    """A base64 JPEG (or PNG) MCP image content block."""

    data: str
    mime_type: str

    @property
    def raw_bytes(self) -> bytes:
        """Decode the base64 payload into bytes."""
        return base64.b64decode(self.data, validate=True)

    @property
    def size_bytes(self) -> int:
        """Decoded payload size in bytes."""
        return len(self.raw_bytes)

    def save(self, path: Union[str, Path]) -> Path:
        """Write the decoded image to *path* and return it."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.raw_bytes)
        return target

    def data_uri(self) -> str:
        """Return a ``data:`` URI suitable for HTML or multimodal model inputs."""
        return f"data:{self.mime_type};base64,{self.data}"


@dataclass(frozen=True)
class ToolInfo:
    """One entry from the MCP ``tools/list`` response."""

    name: str
    description: str
    input_schema: Dict[str, Any]

    @classmethod
    def from_mcp(cls, payload: Mapping[str, Any]) -> ToolInfo:
        name = payload.get("name")
        if not isinstance(name, str) or not name:
            raise DroidPathProtocolError("tools/list entry is missing a string name")
        description = payload.get("description", "")
        schema = payload.get("inputSchema", {})
        if not isinstance(schema, dict):
            schema = {}
        return cls(
            name=name,
            description=description if isinstance(description, str) else "",
            input_schema=schema,
        )


@dataclass(frozen=True)
class ToolResult:
    """Normalized MCP ``tools/call`` result.

    DroidPath returns one text block with a JSON payload (or a plain message)
    and, for ``android_get_ui_tree(include_vision=true)``, a second image block.
    """

    tool_name: str
    text: str
    blocks: Tuple[Dict[str, Any], ...]
    is_error: bool
    elapsed_ms: float

    @property
    def data(self) -> JsonData:
        """Parse the first text block as JSON when possible, else return the raw text."""
        try:
            parsed: JsonData = json.loads(self.text)
        except (TypeError, ValueError):
            return self.text
        return parsed

    @property
    def status(self) -> Optional[str]:
        """Return the DroidPath ``status`` field when the payload is an object."""
        payload = self.data
        if isinstance(payload, dict):
            status = payload.get("status")
            if isinstance(status, str):
                return status
        return None

    @property
    def nodes(self) -> List[Dict[str, Any]]:
        """Return UI nodes from either a bare array or a hybrid ``{"nodes": [...]}`` payload."""
        payload = self.data
        if isinstance(payload, list):
            return [node for node in payload if isinstance(node, dict)]
        if isinstance(payload, dict):
            nodes = payload.get("nodes")
            if isinstance(nodes, list):
                return [node for node in nodes if isinstance(node, dict)]
        return []

    @property
    def vision(self) -> Optional[Dict[str, Any]]:
        """Return the hybrid-vision metadata object when present."""
        payload = self.data
        if isinstance(payload, dict):
            vision = payload.get("vision")
            if isinstance(vision, dict):
                return vision
        return None

    @property
    def image(self) -> Optional[ImageContent]:
        """Return the first MCP image block, if the server attached one."""
        for block in self.blocks:
            if block.get("type") == "image":
                data = block.get("data")
                mime_type = block.get("mimeType") or block.get("mime_type")
                if isinstance(data, str) and isinstance(mime_type, str) and data:
                    return ImageContent(data=data, mime_type=mime_type)
        return None

    @property
    def text_blocks(self) -> List[str]:
        """All text blocks in server order."""
        return [
            block["text"]
            for block in self.blocks
            if block.get("type") == "text" and isinstance(block.get("text"), str)
        ]

    def require_ok(self) -> ToolResult:
        """Raise :class:`DroidPathToolError` when ``isError`` is true."""
        if self.is_error:
            raise DroidPathToolError(self.tool_name, self.text)
        return self

    def require_status(self, *expected: str) -> ToolResult:
        """Assert that the JSON payload ``status`` is one of *expected*."""
        self.require_ok()
        status = self.status
        if status not in expected:
            raise DroidPathToolError(
                self.tool_name,
                f"unexpected status {status!r}; expected one of {', '.join(expected)}: {self.text}",
            )
        return self


@dataclass(frozen=True)
class StoredSetting:
    """One stored Android setting, as ``android_get_setting`` returns it."""

    key: str
    value: Optional[str]  # None when the setting was never stored
    on: Optional[bool]  # None when the value is not clearly on or off
    device: str

    @classmethod
    def from_result(cls, result: ToolResult) -> StoredSetting:
        payload = result.require_ok().data
        if not isinstance(payload, dict):
            raise DroidPathProtocolError("android_get_setting returned no JSON object")
        key, value = payload.get("key"), payload.get("value")
        on, device = payload.get("on"), payload.get("device")
        if (
            not isinstance(key, str)
            or not (value is None or isinstance(value, str))
            or not (on is None or isinstance(on, bool))
            or not isinstance(device, str)
        ):
            raise DroidPathProtocolError("android_get_setting returned an unexpected result")
        return cls(key=key, value=value, on=on, device=device)


@dataclass(frozen=True)
class ServerInfo:
    """Handshake metadata returned by ``initialize``."""

    name: str
    version: str
    protocol_version: str
    capabilities: Dict[str, Any]


def validate_http_url(value: str, *, allowed_schemes: Tuple[str, ...] = ("http", "https")) -> str:
    """Validate a URL used by relay/client helpers (defense against scheme confusion)."""
    parsed = urlparse(value)
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        raise ValueError(f"expected a URL with scheme in {allowed_schemes}, got {value!r}")
    return value
