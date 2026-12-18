import os
import requests
from mcp.server.fastmcp import FastMCP

FLASK_API = os.getenv("FLASK_API", "https://skosmosapi-git-skosmos.2.rahtiapp.fi/search")

mcp = FastMCP(
    "Skosmos MCP Test",
    host="0.0.0.0",
    port=8080,
    stateless_http=True,
    json_response=True,
)

@mcp.tool()
def ping() -> str:
    """Test the MCP server connection."""
    return "MCP connection successful"

@mcp.tool()
def searchConcepts(term: str) -> dict:
    """Search agricultural vocabulary concepts."""
    term = term.strip()
    if not term or len(term) > 200:
        raise ValueError("Search term must contain 1-200 characters.")
    response = requests.get(FLASK_API, params={"term": term}, timeout=20)
    response.raise_for_status()
    return {"term": term, "results": response.json()}

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
