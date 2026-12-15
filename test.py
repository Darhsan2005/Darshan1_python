from mcp.server.mcpserver import MCPServer

mcp = MCPServer("Alexa MCP Server")

@mcp.tool()
def greet(name: str) -> str:
    """Greet a person."""
    return f"Hello {name}! Welcome to Alexa MCP."

@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b

if __name__ == "__main__":
    mcp.run()