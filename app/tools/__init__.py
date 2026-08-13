"""Tools 包 — LangChain Tool Calling 工具集。

每个工具封装一个外部数据源，统一实现 BaseTool 接口供 Agent 调用。
"""

from app.tools.firecrawl_tool import (
    create_firecrawl_scrape_tool,
    create_firecrawl_crawl_tool,
    create_firecrawl_extract_tool,
    create_firecrawl_image_tool,
    create_web_fetch_tool,
    get_all_firecrawl_tools,
)
from app.tools.tavily_tool import create_tavily_search_tool, create_tavily_extract_tool
from app.tools.app_review_tool import create_app_review_tool
from app.tools.knowledge_base_tool import create_knowledge_base_tool

__all__ = [
    "create_firecrawl_scrape_tool",
    "create_firecrawl_crawl_tool",
    "create_firecrawl_extract_tool",
    "create_firecrawl_image_tool",
    "create_web_fetch_tool",
    "get_all_firecrawl_tools",
    "create_tavily_search_tool",
    "create_tavily_extract_tool",
    "create_app_review_tool",
    "create_knowledge_base_tool",
]
