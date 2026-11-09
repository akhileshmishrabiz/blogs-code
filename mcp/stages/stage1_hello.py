from mcp.server.fastmcp import FastMCP

mcp = FastMCP("lab")


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers. Use for simple arithmetic only."""
    return a + b


@mcp.tool()
def get_status(service: str) -> dict:
    """Read-only. Return the health of a service. Use this first when diagnosing an incident."""
    allowed = {"api", "worker"}
    if service not in allowed:
        return {"error": f"unknown service '{service}'; allowed: {sorted(allowed)}"}
    return {"service": service, "status": "healthy"}


if __name__ == "__main__":
    mcp.run()  # stdio transport
