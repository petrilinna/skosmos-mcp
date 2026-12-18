# Skosmos MCP Test

Minimal Streamable HTTP MCP server exposing read-only tools `ping`, `searchConcepts`, `searchExact` and `searchExactBatch`.

## Local test

    pip install -r requirements.txt
    python server.py

Start MCP Inspector with `npx @modelcontextprotocol/inspector`, choose Streamable HTTP and connect to http://localhost:8080/mcp. Call ping, then searchConcepts with term wheat.

## Rahti

Build the Dockerfile, expose port 8080 and create an HTTPS Route with edge TLS termination. The MCP endpoint is the route URL plus /mcp. This repository is private, so configure Git source credentials or use an accessible container image.

The FLASK_API environment variable optionally overrides the upstream search endpoint.

This is an unauthenticated test service. Restrict access where possible, monitor usage, and remove the public route after testing. No production authentication or rate limiting is included. Remote MCP client support and deployment must be verified separately.

## Exact search

- searchExact(term="wheat")
- searchExactBatch(terms=["wheat", "vehnä", "soil moisture"])
- Optional languages argument: ["en", "fi", "sv", ""] (default; empty string means untagged).
- Exact matching is case-sensitive and includes SKOS prefLabel and altLabel across named graphs.
- Batch accepts 1–25 terms, deduplicates terms and returns results grouped by term plus unmatched_terms.
- Use searchConcepts for unmatched terms or when exact candidates are semantically unsuitable.
- A failed SPARQL request raises an error rather than reporting false missing matches.
- SPARQL_API optionally overrides the Fuseki query endpoint. The default is https://fuseki-skosmos.2.rahtiapp.fi/ds/sparql.
- Exact queries use form-encoded HTTP POST with a 30-second request timeout.
- Ranking prefers preferred labels and applies vocabulary bonuses. Identical URIs in different graphs remain separate for provenance.

After rebuilding and deploying in Rahti, reload tools in the ChatGPT plugin and test both new tools. Exact matching and batch performance must be verified against the live Fuseki service.
