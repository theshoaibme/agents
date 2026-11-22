"""Tool allowlist — registrations and LLM schemas come only from YAML catalogs."""

from __future__ import annotations

import importlib
import logging
from typing import Any, Callable, Dict, Optional

from runtime.agent_policy import check_command
from runtime.rbac_gate import check_tool
from tools.catalog import load_tool_catalog, schema_for

logger = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, Callable] = {}
        self._schemas: Dict[str, Dict[str, Any]] = {}
        self._meta: Dict[str, Dict[str, Any]] = {}
        self._load_from_catalog()

    def register_tool(
        self,
        name: str,
        func: Callable,
        schema: Dict[str, Any],
        meta: Optional[Dict[str, Any]] = None,
    ):
        self._tools[name] = func
        self._schemas[name] = schema
        if meta:
            self._meta[name] = meta

    def _load_from_catalog(self) -> None:
        catalog = load_tool_catalog()
        for name, meta in catalog.items():
            module_name = meta.get("module")
            fn_name = meta.get("function")
            if not module_name or not fn_name:
                logger.warning("Tool %s missing module/function in catalog", name)
                continue
            try:
                mod = importlib.import_module(module_name)
                fn = getattr(mod, fn_name)
            except Exception as exc:
                logger.warning("Tool %s not loaded (%s.%s): %s", name, module_name, fn_name, exc)
                continue
            self.register_tool(name, fn, schema_for(name, meta), meta=meta)

    def list_tools(self) -> list:
        return sorted(self._tools.keys())

    def get_schemas(self) -> Dict[str, Any]:
        return self._schemas

    def get_meta(self, name: str) -> dict:
        return dict(self._meta.get(name) or {})

    async def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name not in self._tools:
            raise ValueError(f"Tool '{tool_name}' is not in the approved sandbox allowlist.")
        meta = self._meta.get(tool_name) or {}
        args = dict(arguments or {})
        reply_lang = str(args.pop("_reply_lang", None) or args.pop("reply_lang", None) or "en")
        # Optional override; normally set via permission_scope from session ctx
        perms_override = args.pop("_permissions", None)
        # Injected by BaseAgent from portal ctx — keep for tool body
        user_id = args.pop("_user_id", None)
        tenant_id = args.pop("_tenant_id", None)
        client_action = args.pop("_client_action", None)
        if user_id is not None and "user_id" not in args:
            args["user_id"] = user_id
        if tenant_id is not None and "tenant_id" not in args:
            args["tenant_id"] = tenant_id
        if client_action is not None:
            args["client_action"] = client_action

        cmd_ok, cmd_deny = check_command(tool_name, reply_lang=reply_lang)
        if not cmd_ok and cmd_deny is not None:
            logger.info("command denied tool=%s", tool_name)
            return cmd_deny

        allowed, deny = check_tool(
            tool_name,
            meta=meta,
            permissions=perms_override if isinstance(perms_override, list) else None,
            reply_lang=reply_lang,
            arguments=args,
        )
        if not allowed and deny is not None:
            logger.info("rbac denied tool=%s permission=%s", tool_name, deny.get("permission"))
            return deny

        if meta.get("requires_confirm") and not args.get("confirmed"):
            return {
                "ok": False,
                "needs_confirm": True,
                "action": tool_name,
                "message": "Set confirmed=true after human approval.",
            }
        try:
            return await self._tools[tool_name](**args)
        except Exception as exc:
            logger.error("Error executing tool %s: %s", tool_name, exc)
            return {"error": str(exc), "status": "failed"}

    async def execute(self, tool_name: str, **arguments) -> Dict[str, Any]:
        return await self.execute_tool(tool_name, arguments)


tool_registry = ToolRegistry()
