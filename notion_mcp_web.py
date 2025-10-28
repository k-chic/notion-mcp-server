#!/usr/bin/env python3
"""
Notion MCP Server - Web Version (HTTP Transport)
A remote MCP server that can be accessed from Claude.ai web version
"""

import os
import json
import asyncio
from typing import Optional, List, Dict, Any
from enum import Enum

import httpx
from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP

# Initialize MCP server with HTTP transport
mcp = FastMCP("notion_mcp")

# Constants
NOTION_API_VERSION = "2022-06-28"
NOTION_API_BASE = "https://api.notion.com/v1"
CHARACTER_LIMIT = 25000

# Rate limiting settings
WRITE_DELAY_MS = 500
READ_DELAY_MS = 300
MAX_RETRIES = 5

_last_write_time: Optional[float] = None


class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class NotionAPIError(Exception):
    """Custom exception for Notion API errors."""
    pass


def get_notion_headers() -> Dict[str, str]:
    """Get headers for Notion API requests."""
    api_key = os.getenv("NOTION_API_KEY")
    if not api_key:
        raise NotionAPIError(
            "NOTION_API_KEY environment variable is not set. "
            "Please set it with your Notion Integration token."
        )
    
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_API_VERSION
    }


async def rate_limit_delay(is_write: bool = False):
    """Apply rate limiting delay based on operation type."""
    global _last_write_time
    
    if is_write:
        if _last_write_time:
            elapsed = asyncio.get_event_loop().time() - _last_write_time
            if elapsed < WRITE_DELAY_MS / 1000:
                await asyncio.sleep((WRITE_DELAY_MS / 1000) - elapsed)
        _last_write_time = asyncio.get_event_loop().time()
    else:
        await asyncio.sleep(READ_DELAY_MS / 1000)


async def retry_with_backoff(func, *args, **kwargs):
    """Execute function with exponential backoff retry logic."""
    retryable_codes = {429, 408, 409, 425, 500, 502, 503, 504}
    
    for attempt in range(MAX_RETRIES):
        try:
            return await func(*args, **kwargs)
        except httpx.HTTPStatusError as e:
            if e.response.status_code in retryable_codes:
                if attempt < MAX_RETRIES - 1:
                    wait_time = 2 ** attempt
                    await asyncio.sleep(wait_time)
                    continue
            raise NotionAPIError(
                f"API request failed: {e.response.status_code} - {e.response.text}"
            )
        except Exception as e:
            raise NotionAPIError(f"Unexpected error: {str(e)}")
    
    raise NotionAPIError(f"Max retries ({MAX_RETRIES}) exceeded")


async def notion_request(
    method: str,
    endpoint: str,
    data: Optional[Dict[str, Any]] = None,
    is_write: bool = False
) -> Dict[str, Any]:
    """Make a request to the Notion API with rate limiting and retry logic."""
    
    async def _make_request():
        await rate_limit_delay(is_write=is_write)
        
        url = f"{NOTION_API_BASE}/{endpoint}"
        headers = get_notion_headers()
        
        async with httpx.AsyncClient(timeout=30.0) as client:
            if method == "GET":
                response = await client.get(url, headers=headers)
            elif method == "POST":
                response = await client.post(url, headers=headers, json=data)
            elif method == "PATCH":
                response = await client.patch(url, headers=headers, json=data)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            response.raise_for_status()
            return response.json()
    
    return await retry_with_backoff(_make_request)


def format_page_properties(properties: Dict[str, Any], format: ResponseFormat) -> str:
    """Format page properties for output."""
    if format == ResponseFormat.JSON:
        return json.dumps(properties, indent=2, ensure_ascii=False)
    
    # Markdown format
    output = []
    for name, prop in properties.items():
        prop_type = prop.get("type", "unknown")
        
        if prop_type == "title":
            title_items = prop.get("title", [])
            if title_items:
                text = "".join([item.get("plain_text", "") for item in title_items])
                output.append(f"**{name}**: {text}")
        
        elif prop_type == "rich_text":
            text_items = prop.get("rich_text", [])
            if text_items:
                text = "".join([item.get("plain_text", "") for item in text_items])
                output.append(f"**{name}**: {text}")
        
        elif prop_type == "number":
            number = prop.get("number")
            if number is not None:
                output.append(f"**{name}**: {number}")
        
        elif prop_type == "select":
            select = prop.get("select")
            if select:
                output.append(f"**{name}**: {select.get('name', '')}")
        
        elif prop_type == "multi_select":
            multi_select = prop.get("multi_select", [])
            if multi_select:
                names = ", ".join([item.get("name", "") for item in multi_select])
                output.append(f"**{name}**: {names}")
        
        elif prop_type == "date":
            date_obj = prop.get("date")
            if date_obj:
                start = date_obj.get("start", "")
                end = date_obj.get("end")
                if end:
                    output.append(f"**{name}**: {start} → {end}")
                else:
                    output.append(f"**{name}**: {start}")
        
        elif prop_type == "checkbox":
            checkbox = prop.get("checkbox", False)
            output.append(f"**{name}**: {'☑' if checkbox else '☐'}")
        
        elif prop_type == "url":
            url = prop.get("url")
            if url:
                output.append(f"**{name}**: {url}")
        
        elif prop_type == "email":
            email = prop.get("email")
            if email:
                output.append(f"**{name}**: {email}")
        
        elif prop_type == "phone_number":
            phone = prop.get("phone_number")
            if phone:
                output.append(f"**{name}**: {phone}")
    
    return "\n".join(output) if output else "No properties"


def truncate_response(content: str, message: str = "") -> str:
    """Truncate response if it exceeds CHARACTER_LIMIT."""
    if len(content) <= CHARACTER_LIMIT:
        return content
    
    truncated = content[:CHARACTER_LIMIT]
    truncation_msg = f"\n\n⚠️ **Response truncated** (exceeded {CHARACTER_LIMIT} characters)"
    if message:
        truncation_msg += f"\n{message}"
    
    return truncated + truncation_msg


# ============================================================================
# Tool Definitions (same as desktop version)
# ============================================================================

class SearchInput(BaseModel):
    """Input model for searching Notion content."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )
    
    query: str = Field(
        ...,
        description="Search query text (e.g., 'project plan', 'meeting notes')",
        min_length=1,
        max_length=500
    )
    filter_type: Optional[str] = Field(
        default=None,
        description="Filter by object type: 'page' or 'database'. Leave empty to search both."
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable"
    )
    limit: int = Field(
        default=20,
        description="Maximum number of results to return (1-100)",
        ge=1,
        le=100
    )


@mcp.tool(
    name="notion_search",
    annotations={
        "title": "Search Notion Workspace",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def notion_search(params: SearchInput) -> str:
    """Search for pages and databases in your Notion workspace."""
    search_data: Dict[str, Any] = {
        "query": params.query,
        "page_size": params.limit
    }
    
    if params.filter_type:
        search_data["filter"] = {
            "property": "object",
            "value": params.filter_type
        }
    
    results = await notion_request("POST", "search", data=search_data, is_write=False)
    
    if params.response_format == ResponseFormat.JSON:
        return truncate_response(json.dumps(results, indent=2, ensure_ascii=False))
    
    output = [f"# Search Results for: {params.query}\n"]
    
    items = results.get("results", [])
    if not items:
        output.append("No results found.")
    else:
        output.append(f"Found {len(items)} result(s):\n")
        
        for idx, item in enumerate(items, 1):
            obj_type = item.get("object", "unknown")
            item_id = item.get("id", "")
            url = item.get("url", "")
            
            title = "Untitled"
            if obj_type == "page":
                properties = item.get("properties", {})
                for prop_name, prop_value in properties.items():
                    if prop_value.get("type") == "title":
                        title_items = prop_value.get("title", [])
                        if title_items:
                            title = "".join([t.get("plain_text", "") for t in title_items])
                        break
            elif obj_type == "database":
                title_items = item.get("title", [])
                if title_items:
                    title = "".join([t.get("plain_text", "") for t in title_items])
            
            created_time = item.get("created_time", "")
            last_edited = item.get("last_edited_time", "")
            
            output.append(f"## {idx}. {title}")
            output.append(f"- **Type**: {obj_type}")
            output.append(f"- **ID**: `{item_id}`")
            output.append(f"- **URL**: {url}")
            output.append(f"- **Created**: {created_time}")
            output.append(f"- **Last Edited**: {last_edited}\n")
    
    has_more = results.get("has_more", False)
    if has_more:
        output.append("\n⚠️ More results available. Consider refining your search query.")
    
    return truncate_response(
        "\n".join(output),
        "Use a more specific search query to narrow results."
    )


# Add other tools here (query_database, get_page, create_page, update_page)
# ... (same implementation as desktop version)


# Run the MCP server with HTTP transport
if __name__ == "__main__":
    import uvicorn
    
    # Get port from environment or use default
    port = int(os.getenv("PORT", 8000))
    
    # Run with SSE transport for web access
    print(f"🚀 Starting Notion MCP Server on http://0.0.0.0:{port}")
    print(f"📝 MCP endpoint: http://0.0.0.0:{port}/sse")
    print(f"🔑 Make sure NOTION_API_KEY is set")
    
    mcp.run(transport="sse", port=port, host="0.0.0.0")
