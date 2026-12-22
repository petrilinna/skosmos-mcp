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


## SADAP-D 0.2 evidence
Search responses include a server-issued UUID (response_id). Exact searches return actual SKOS definitions and languages, including rdf:value nodes, with deterministic selection; absence is null, not an empty or invented definition. Alternatives are retained. The legacy Flask search retains its JSON-array contract.

Call getVocabularySnapshot before and after the SADAP run. It reads actual named graph and scheme/ontology release metadata and returns a canonical metadata fingerprint. RELEASE_METADATA_ONLY is not a content snapshot: vocabulary_snapshot remains null, and SADAP must not use a reviewed cache or claim a controlled repeat.
To enable ATTESTED_IMMUTABLE only after independently exporting and verifying the complete immutable vocabulary dataset used by BOTH endpoints, set VOCABULARY_IMMUTABLE=true, VOCABULARY_SNAPSHOT_SHA256 to the SHA-256 of that exact frozen dataset export, VOCABULARY_RELEASE_METADATA_SHA256 to the fingerprint returned by the tool, and VOCABULARY_SNAPSHOT_ATTESTATION to the operator's actual verification evidence/locator. Do not set these on a mutable dataset or for an unverified export. The server checks metadata agreement, not the live RDF content hash. Clear the configuration on updates and rebuild the snapshot. No automatic snapshot or expert approval from a software version.
Deploy via Rahti, reload MCP tools and test all three search routes and getVocabularySnapshot. The snapshot claims apply to searchConcepts only when the Flask upstream is the same verified immutable dataset.

## SADAP-F-0.1
The numerical algorithms execute in petrilinna/skosmosapi, not in MCP. After deploying the updated API with SEMANTIC_ENABLED=true, deploy this revision, set SEMANTIC_API (defaults to FLASK_API's sibling /semantic), set matching SEMANTIC_API_TOKEN only if configured on the API, and reload MCP tools. Keep existing searchExact/searchExactBatch/searchConcepts/snapshot unchanged. Six new tools: getSemanticModelInfo, calculateTextSimilarity, getConceptHierarchy, calculateConceptDistance, rankSemanticCandidates, searchSemanticConcepts. Full upstream envelopes pass through unchanged, failures return explicit NOT_CHECKED with no made-up server response ID. getVocabularySnapshot now also includes the configured SPARQL endpoint digest; this is not a frozen content hash.
Test kala/ahven and kala/tulivuori with actual model; expected broadly nearer vs farther, not preassigned numeric scores. Use actual URI/graph pairs for graph comparisons. The optional index needs a separately exported and built corpus. Never put raw observations or secrets in scoring queries. The MCP test route is still unauthenticated; restrict it as noted above; API token by itself does not secure an exposed MCP route.

### F9 semantic matrix
Redeploy the matching F9 skosmosapi and MCP image, then reload tool discovery.
Call calculateSemanticMatrix(texts_a=["air temperature","relative humidity","volcano"],
texts_b=null); verify actual MEASURED result, symmetric 3×3 matrix (unit diagonal
for nontruncated texts), pinned model and server response ID, not predefined
numerical scores. Test rectangular texts_b=["temperature","wind speed"] and
confirm shape 3×2. If service is unavailable, explicit NOT_CHECKED; do not make up
scores. Never send raw observations or sensitive field labels.
