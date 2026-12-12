from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from search import CardIndex, Mode, load_json, terms


server = MCPServer("Поиск подсказок ОКТЧ")
index = CardIndex(load_json("cards.json"))


class SearchResult(BaseModel):
    hits: list[dict]


@server.tool()
def search_hints(
    query: Annotated[str, Field(min_length=1, max_length=2000)],
    mode: Mode = "linked",
    limit: Annotated[int, Field(ge=1, le=len(index.cards), strict=True)] = 3,
) -> SearchResult:
    """Поиск по ОКТЧ. bm25 — по словам, sheet — сосед из листка, linked — по ссылке лидера."""
    if not terms(query):
        raise ToolError("Вопрос должен содержать хотя бы одно слово или число.")
    return SearchResult(hits=index.retrieve(query, mode, limit))


if __name__ == "__main__":
    server.run(transport="stdio")
