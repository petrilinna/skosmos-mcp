import os
import json
import re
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


SPARQL_API = os.getenv("SPARQL_API", "https://fuseki-skosmos.2.rahtiapp.fi/ds/sparql")
MAX_BATCH = 25
GRAPH_PRIORITY = {
    "http://aims.fao.org/aos/agrovoc/": 10,
    "https://lod.nal.usda.gov/nalt": 5,
    "http://www.yso.fi/onto/yso": 2,
}

def _validate_term(term: str) -> str:
    term = term.strip()
    if not term or len(term) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in term):
        raise ValueError("Search term must contain 1-200 characters without control characters.")
    return term

def _exact_batch(terms: list[str], languages: list[str]) -> dict:
    if not 1 <= len(terms) <= MAX_BATCH:
        raise ValueError("Provide 1-25 terms.")
    if not 1 <= len(languages) <= 5:
        raise ValueError("Provide 1-5 languages.")
    languages = list(dict.fromkeys(lang.lower() for lang in languages))
    if any(lang and not re.fullmatch(r"[a-z]+(?:-[a-z0-9]+)*", lang) for lang in languages):
        raise ValueError("Invalid language tag.")
    terms = list(dict.fromkeys(_validate_term(term) for term in terms))
    rows = []
    for term in terms:
        for lang in languages:
            literal = json.dumps(term, ensure_ascii=False)
            tagged = literal + ("@" + lang if lang else "")
            rows.append(f"({literal} {tagged})")
    query = """
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?term ?graph ?concept ?label ?predicate
WHERE {
  VALUES (?term ?label) { """ + " ".join(rows) + """ }
  VALUES ?predicate { skos:prefLabel skos:altLabel }
  GRAPH ?graph { ?concept ?predicate ?label . FILTER(isIRI(?concept)) }
}
"""
    response = requests.post(
        SPARQL_API, data={"query": query},
        headers={"Accept": "application/sparql-results+json"}, timeout=30,
    )
    response.raise_for_status()
    grouped = {term: {} for term in terms}
    for row in response.json()["results"]["bindings"]:
        term = row["term"]["value"]
        graph = row["graph"]["value"]
        uri = row["concept"]["value"]
        label = row["label"]["value"]
        language = row["label"].get("xml:lang", "")
        preferred = row["predicate"]["value"].endswith("#prefLabel")
        candidate = {
            "uri": uri, "graph": graph, "label": label,
            "label_language": language, "match_type": "exact",
            "label_type": "prefLabel" if preferred else "altLabel",
            "score": (100 if preferred else 95) + GRAPH_PRIORITY.get(graph, 0),
        }
        key = (uri, graph, language)
        previous = grouped[term].get(key)
        if previous is None or candidate["score"] > previous["score"]:
            grouped[term][key] = candidate
    results = {
        term: sorted(matches.values(), key=lambda c: (-c["score"], c["uri"], c["graph"], c["label_language"]))
        for term, matches in grouped.items()
    }
    return {
        "results": results,
        "unmatched_terms": [term for term in terms if not results[term]],
        "match_mode": "case_sensitive_exact",
    }

@mcp.tool()
def searchExact(term: str, languages: list[str] | None = None) -> dict:
    """Find exact case-sensitive SKOS preferred or alternative labels using SPARQL. Defaults to English, Finnish, Swedish and untagged labels. Assess semantic suitability before selecting a URI."""
    batch = _exact_batch([term], ["en", "fi", "sv", ""] if languages is None else languages)
    return {"term": term.strip(), "results": batch["results"][term.strip()],
            "match_mode": batch["match_mode"]}

@mcp.tool()
def searchExactBatch(terms: list[str], languages: list[str] | None = None) -> dict:
    """Find exact SKOS labels for up to 25 terms in one SPARQL query. Use searchConcepts for unmatched terms or unsuitable exact candidates. Errors are not treated as missing matches."""
    return _exact_batch(terms, ["en", "fi", "sv", ""] if languages is None else languages)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
