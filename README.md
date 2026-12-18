# Skosmos MCP Test

Minimal Streamable HTTP MCP server exposing read-only tools `ping` and `searchConcepts`.

## Local test

    pip install -r requirements.txt
    python server.py

Start MCP Inspector with `npx @modelcontextprotocol/inspector`, choose Streamable HTTP and connect to http://localhost:8080/mcp. Call ping, then searchConcepts with term wheat.

## Rahti

Build the Dockerfile, expose port 8080 and create an HTTPS Route with edge TLS termination. The MCP endpoint is the route URL plus /mcp. This repository is private, so configure Git source credentials or use an accessible container image.

The FLASK_API environment variable optionally overrides the upstream search endpoint.

This is an unauthenticated test service. Restrict access where possible, monitor usage, and remove the public route after testing. No production authentication or rate limiting is included. Remote MCP client support and deployment must be verified separately.
