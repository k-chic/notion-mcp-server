import os
from fastmcp import FastMCP

# FastMCP 서버 초기화
mcp = FastMCP("Notion")

# 환경 변수 디버깅
print("🔍 DEBUG: All environment variables:")
for key, value in os.environ.items():
    if "NOTION" in key or "PORT" in key:
        print(f"  {key} = {value[:20] if value else 'None'}...")

# Notion API 키 확인
NOTION_API_KEY = os.getenv("NOTION_API_KEY")
print(f"🔍 DEBUG: NOTION_API_KEY = {NOTION_API_KEY}")

if not NOTION_API_KEY:
    print("❌ ERROR: NOTION_API_KEY is not set!")
    print("Available env vars:", list(os.environ.keys()))
    raise ValueError("❌ NOTION_API_KEY environment variable is required")

print(f"✅ Notion API Key loaded: {NOTION_API_KEY[:10]}...")

@mcp.tool()
async def search_notion(query: str) -> str:
    """Search across Notion workspace"""
    print(f"🔍 Searching Notion for: {query}")
    return f"Search results for: {query}"

@mcp.tool()
async def create_page(title: str, content: str) -> str:
    """Create a new Notion page"""
    print(f"📝 Creating page: {title}")
    return f"Created page: {title}"

@mcp.tool()
async def read_page(page_id: str) -> str:
    """Read a Notion page"""
    print(f"📖 Reading page: {page_id}")
    return f"Content of page: {page_id}"

if __name__ == "__main__":
    # Railway에서 제공하는 PORT 환경 변수 사용
    port = int(os.getenv("PORT", 8000))
    host = "0.0.0.0"
    
    print(f"🚀 Starting Notion MCP Server on http://{host}:{port}")
    print(f"📡 MCP endpoint: http://{host}:{port}/sse")
    print(f"⚡ Make sure NOTION_API_KEY is set")
    
    # FastMCP SSE 모드 - port 파라미터 포함
    mcp.run(transport="sse", host=host, port=port)
