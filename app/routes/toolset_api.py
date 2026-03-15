"""app/routes/toolset_api.py — Toolset (code memory) API."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/toolset", tags=["toolset"])


@router.get("")
async def get_toolset():
    try:
        from toolset.manager import get_toolset_manager
        mgr     = get_toolset_manager()
        tools   = mgr.get_all_tools()
        summary = mgr.get_summary()
        return {
            "tools":   [t.to_dict() for t in tools],
            "summary": {
                "total_tools": summary["total_tools"],
                "by_category": summary["by_category"],
                "total_uses":  summary["total_uses"],
            },
        }
    except Exception as e:
        return {"tools": [], "summary": {}, "error": str(e)}


@router.delete("/{tool_id}")
async def delete_tool(tool_id: str):
    from toolset.manager import get_toolset_manager
    ok = get_toolset_manager().delete_tool(tool_id)
    if not ok:
        raise HTTPException(404, "Tool not found")
    return {"ok": True}
