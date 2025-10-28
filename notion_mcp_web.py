import os
from fastmcp import FastMCP
import httpx
import asyncio
from typing import Optional, Dict, Any, List

# FastMCP 서버 초기화
mcp = FastMCP("Notion")

# Notion API 키 확인
NOTION_API_KEY = os.getenv("NOTION_API_KEY")
print(f"🔍 DEBUG: NOTION_API_KEY from env = {NOTION_API_KEY}")

# 임시: 환경 변수가 없으면 직접 설정 (테스트용)
if not NOTION_API_KEY:
    print("⚠️ WARNING: Using hardcoded API key for testing!")
    NOTION_API_KEY = "ntn_4S46O975U61SYX1ngtW1frdHDLBfJJuWIhQ1FRBfs21gQ3"

if not NOTION_API_KEY:
    raise ValueError("❌ NOTION_API_KEY environment variable is required")

print(f"✅ Notion API Key loaded: {NOTION_API_KEY[:10]}...")

# Notion API 설정
NOTION_VERSION = "2022-06-28"
NOTION_BASE_URL = "https://api.notion.com/v1"

# Rate limiting 설정 (Notion API 가이드라인 준수)
RATE_LIMIT_DELAY = 0.5  # 500ms between requests
MAX_RETRIES = 5
RETRY_DELAYS = [1, 2, 4, 8, 16]  # 지수 백오프

# HTTP 클라이언트
client = httpx.AsyncClient(
    headers={
        "Authorization": f"Bearer {NOTION_API_KEY}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json"
    },
    timeout=30.0
)

async def notion_request(
    method: str,
    endpoint: str,
    **kwargs
) -> Dict[str, Any]:
    """
    Notion API 요청을 처리하는 헬퍼 함수
    Rate limiting과 재시도 로직 포함
    """
    url = f"{NOTION_BASE_URL}{endpoint}"
    
    for attempt in range(MAX_RETRIES):
        try:
            # Rate limiting: 요청 간 대기
            if attempt > 0:
                await asyncio.sleep(RETRY_DELAYS[attempt - 1])
            else:
                await asyncio.sleep(RATE_LIMIT_DELAY)
            
            response = await client.request(method, url, **kwargs)
            
            # 성공
            if response.status_code == 200:
                return response.json()
            
            # 재시도 가능한 에러
            if response.status_code in [429, 408, 409, 425] or response.status_code >= 500:
                error_msg = f"Retry attempt {attempt + 1}/{MAX_RETRIES} - Status {response.status_code}"
                print(f"⚠️ {error_msg}")
                if attempt < MAX_RETRIES - 1:
                    continue
                else:
                    return {
                        "error": f"Max retries exceeded: {response.status_code}",
                        "details": response.text
                    }
            
            # 재시도 불가능한 에러
            return {
                "error": f"Request failed: {response.status_code}",
                "details": response.text
            }
            
        except Exception as e:
            print(f"❌ Exception on attempt {attempt + 1}: {str(e)}")
            if attempt < MAX_RETRIES - 1:
                continue
            return {"error": f"Request exception: {str(e)}"}
    
    return {"error": "Max retries exceeded"}

@mcp.tool()
async def search_notion(query: str) -> str:
    """Search across Notion workspace"""
    print(f"🔍 Searching Notion for: {query}")
    
    result = await notion_request(
        "POST",
        "/search",
        json={"query": query, "page_size": 10}
    )
    
    if "error" in result:
        return f"Error: {result['error']}"
    
    results = result.get("results", [])
    if not results:
        return f"No results found for: {query}"
    
    output = f"Found {len(results)} results for '{query}':\n\n"
    for item in results:
        title = "Untitled"
        if item["object"] == "page":
            props = item.get("properties", {})
            title_prop = props.get("title") or props.get("Title") or props.get("Name")
            if title_prop and title_prop.get("title"):
                title = title_prop["title"][0]["plain_text"]
        
        output += f"- {title} (ID: {item['id']})\n"
    
    return output

@mcp.tool()
async def query_database(
    database_id: str,
    filter_conditions: Optional[str] = None,
    sorts: Optional[str] = None,
    page_size: int = 100
) -> str:
    """
    Query a Notion database with optional filters and sorting
    
    Args:
        database_id: The ID of the database to query
        filter_conditions: JSON string of filter conditions (optional)
        sorts: JSON string of sort conditions (optional)
        page_size: Number of results per page (max 100)
    """
    print(f"📊 Querying database: {database_id}")
    
    # 요청 body 구성
    body: Dict[str, Any] = {"page_size": min(page_size, 100)}
    
    if filter_conditions:
        import json
        try:
            body["filter"] = json.loads(filter_conditions)
        except json.JSONDecodeError:
            return "Error: Invalid filter_conditions JSON"
    
    if sorts:
        import json
        try:
            body["sorts"] = json.loads(sorts)
        except json.JSONDecodeError:
            return "Error: Invalid sorts JSON"
    
    result = await notion_request(
        "POST",
        f"/databases/{database_id}/query",
        json=body
    )
    
    if "error" in result:
        return f"Error: {result['error']}\nDetails: {result.get('details', 'N/A')}"
    
    results = result.get("results", [])
    has_more = result.get("has_more", False)
    
    output = f"Found {len(results)} pages"
    if has_more:
        output += " (more available with pagination)"
    output += ":\n\n"
    
    for page in results:
        props = page.get("properties", {})
        title = "Untitled"
        
        # 제목 찾기
        for prop_name, prop_value in props.items():
            if prop_value.get("type") == "title" and prop_value.get("title"):
                title = prop_value["title"][0]["plain_text"]
                break
        
        output += f"- {title}\n"
        output += f"  ID: {page['id']}\n"
        
        # 주요 속성 표시
        for prop_name, prop_value in list(props.items())[:5]:
            prop_type = prop_value.get("type")
            if prop_type == "title":
                continue
            elif prop_type == "rich_text" and prop_value.get("rich_text"):
                text = prop_value["rich_text"][0]["plain_text"]
                output += f"  {prop_name}: {text}\n"
            elif prop_type == "select" and prop_value.get("select"):
                output += f"  {prop_name}: {prop_value['select']['name']}\n"
            elif prop_type == "status" and prop_value.get("status"):
                output += f"  {prop_name}: {prop_value['status']['name']}\n"
            elif prop_type == "date" and prop_value.get("date"):
                output += f"  {prop_name}: {prop_value['date']['start']}\n"
        
        output += "\n"
    
    return output

@mcp.tool()
async def create_database_page(
    database_id: str,
    properties_json: str
) -> str:
    """
    Create a new page in a Notion database
    
    Args:
        database_id: The ID of the database
        properties_json: JSON string of page properties
    """
    print(f"📝 Creating page in database: {database_id}")
    
    import json
    try:
        properties = json.loads(properties_json)
    except json.JSONDecodeError:
        return "Error: Invalid properties_json"
    
    body = {
        "parent": {"database_id": database_id},
        "properties": properties
    }
    
    result = await notion_request(
        "POST",
        "/pages",
        json=body
    )
    
    if "error" in result:
        return f"Error: {result['error']}\nDetails: {result.get('details', 'N/A')}"
    
    page_id = result.get("id", "unknown")
    return f"✅ Successfully created page!\nPage ID: {page_id}"

@mcp.tool()
async def read_page(page_id: str) -> str:
    """Read a Notion page and return its properties"""
    print(f"📖 Reading page: {page_id}")
    
    result = await notion_request("GET", f"/pages/{page_id}")
    
    if "error" in result:
        return f"Error: {result['error']}"
    
    props = result.get("properties", {})
    output = f"Page ID: {page_id}\n\n"
    
    for prop_name, prop_value in props.items():
        prop_type = prop_value.get("type")
        output += f"{prop_name} ({prop_type}): "
        
        if prop_type == "title" and prop_value.get("title"):
            output += prop_value["title"][0]["plain_text"]
        elif prop_type == "rich_text" and prop_value.get("rich_text"):
            output += prop_value["rich_text"][0]["plain_text"]
        elif prop_type == "select" and prop_value.get("select"):
            output += prop_value["select"]["name"]
        elif prop_type == "status" and prop_value.get("status"):
            output += prop_value["status"]["name"]
        elif prop_type == "date" and prop_value.get("date"):
            output += str(prop_value["date"])
        else:
            output += "..."
        
        output += "\n"
    
    return output

@mcp.tool()
async def update_page(
    page_id: str,
    properties_json: str
) -> str:
    """
    Update properties of an existing Notion page
    
    Args:
        page_id: The ID of the page to update
        properties_json: JSON string of properties to update
    """
    print(f"✏️ Updating page: {page_id}")
    
    import json
    try:
        properties = json.loads(properties_json)
    except json.JSONDecodeError:
        return "Error: Invalid properties_json"
    
    body = {"properties": properties}
    
    result = await notion_request(
        "PATCH",
        f"/pages/{page_id}",
        json=body
    )
    
    if "error" in result:
        return f"Error: {result['error']}\nDetails: {result.get('details', 'N/A')}"
    
    return f"✅ Successfully updated page: {page_id}"

if __name__ == "__main__":
    # Railway에서 제공하는 PORT 환경 변수 사용
    port = int(os.getenv("PORT", 8000))
    host = "0.0.0.0"
    
    print(f"🚀 Starting Notion MCP Server on http://{host}:{port}")
    print(f"📡 MCP endpoint: http://{host}:{port}/sse")
    print(f"⚡ Make sure NOTION_API_KEY is set")
    
    # FastMCP SSE 모드 - port 파라미터 포함
    mcp.run(transport="sse", host=host, port=port)
