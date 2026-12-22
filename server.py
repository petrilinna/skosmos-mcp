import os
import json
import re
import uuid
import hashlib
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
    return {"term": term, "results": response.json(), "response_id": str(uuid.uuid4()), "definition_source": "Skosmos REST upstream"}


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
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
SELECT DISTINCT ?term ?graph ?concept ?label ?predicate ?definition
WHERE {
  VALUES (?term ?label) { """ + " ".join(rows) + """ }
  VALUES ?predicate { skos:prefLabel skos:altLabel }
  GRAPH ?graph {
    ?concept ?predicate ?label . FILTER(isIRI(?concept))
    OPTIONAL {
      { ?concept skos:definition ?definition . FILTER(isLiteral(?definition)) }
      UNION { ?concept skos:definition/rdf:value ?definition . FILTER(isLiteral(?definition)) }
      FILTER(LANG(?definition) = "" || LANGMATCHES(LANG(?definition), "en") ||
             LANGMATCHES(LANG(?definition), "fi") || LANGMATCHES(LANG(?definition), "sv"))
    }
  }
}
"""
    response = requests.post(
        SPARQL_API, data={"query": query},
        headers={"Accept": "application/sparql-results+json"}, timeout=30,
    )
    response.raise_for_status()
    grouped = {term: {} for term in terms}
    definitions = {}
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
        d=row.get("definition",{})
        if d.get("value"):
            definitions.setdefault((uri,graph),set()).add((d.get("xml:lang",""),d["value"]))
        previous = grouped[term].get(key)
        if previous is None or candidate["score"] > previous["score"]:
            grouped[term][key] = candidate
    results = {
        term: sorted(matches.values(), key=lambda c: (-c["score"], c["uri"], c["graph"], c["label_language"]))
        for term, matches in grouped.items()
    }
    for candidates in results.values():
        for candidate in candidates:
            ds=sorted(definitions.get((candidate["uri"],candidate["graph"]),set()),
                      key=lambda d: ({"en":0,"fi":1,"sv":2,"":3}.get(d[0],4),d[0],d[1]))
            candidate["definitions"]=[{"language":lang,"text":value,"predicate":"http://www.w3.org/2004/02/skos/core#definition"} for lang,value in ds]
            candidate["definition"]=ds[0][1] if ds else None
            candidate["definition_language"]=ds[0][0] if ds else None
    return {
        "response_id": str(uuid.uuid4()),
        "results": results,
        "unmatched_terms": [term for term in terms if not results[term]],
        "match_mode": "case_sensitive_exact",
    }

@mcp.tool()
def searchExact(term: str, languages: list[str] | None = None) -> dict:
    """Find exact case-sensitive SKOS preferred or alternative labels using SPARQL. Defaults to English, Finnish, Swedish and untagged labels. Assess semantic suitability before selecting a URI."""
    batch = _exact_batch([term], ["en", "fi", "sv", ""] if languages is None else languages)
    return {"term": term.strip(), "results": batch["results"][term.strip()],
            "match_mode": batch["match_mode"], "response_id":batch["response_id"]}

@mcp.tool()
def searchExactBatch(terms: list[str], languages: list[str] | None = None) -> dict:
    """Find exact SKOS labels for up to 25 terms in one SPARQL query. Use searchConcepts for unmatched terms or unsuitable exact candidates. Errors are not treated as missing matches."""
    return _exact_batch(terms, ["en", "fi", "sv", ""] if languages is None else languages)

@mcp.tool()
def getVocabularySnapshot() -> dict:
    """Read actual named-graph vocabulary release metadata. A verified externally frozen export
    can be attested by the operator; graph release metadata alone is NOT a content snapshot."""
    query = """
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX dct: <http://purl.org/dc/terms/>
SELECT DISTINCT ?graph ?resource ?predicate ?value WHERE {
  GRAPH ?graph {
    { ?resource a skos:ConceptScheme } UNION { ?resource a owl:Ontology }
    OPTIONAL { VALUES ?predicate { owl:versionIRI owl:versionInfo dct:modified dct:issued }
               ?resource ?predicate ?value . FILTER(!isBlank(?value)) }
    FILTER(isIRI(?resource))
  }
}
"""
    response=requests.post(SPARQL_API,data={"query":query},headers={"Accept":"application/sparql-results+json"},timeout=30)
    response.raise_for_status()
    rows=response.json()["results"]["bindings"]
    # Include every named graph (including graphs without a scheme/version) in metadata fingerprint.
    graph_query="SELECT DISTINCT ?graph WHERE { GRAPH ?graph { ?s ?p ?o } }"
    graph_response=requests.post(SPARQL_API,data={"query":graph_query},headers={"Accept":"application/sparql-results+json"},timeout=30)
    graph_response.raise_for_status()
    graphs=sorted({x["graph"]["value"] for x in graph_response.json()["results"]["bindings"]})
    def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    releases=[json.loads(x) for x in sorted({canonical(row) for row in rows})]
    metadata={"graphs":graphs,"release_statements":releases}
    metadata_sha=hashlib.sha256(canonical(metadata).encode()).hexdigest()
    pin=os.getenv("VOCABULARY_SNAPSHOT_SHA256","").strip().lower()
    expected=os.getenv("VOCABULARY_RELEASE_METADATA_SHA256","").strip().lower()
    attestation=os.getenv("VOCABULARY_SNAPSHOT_ATTESTATION","").strip()
    valid=bool(graphs and re.fullmatch(r"[a-f0-9]{64}",pin) and metadata_sha==expected and attestation and os.getenv("VOCABULARY_IMMUTABLE","").lower()=="true")
    return {"response_id":str(uuid.uuid4()),"vocabulary_snapshot":"sha256:"+pin if valid else None,
            "snapshot_status":"ATTESTED_IMMUTABLE" if valid else "RELEASE_METADATA_ONLY",
            "release_metadata_sha256":metadata_sha,**metadata,
            "endpoint_sha256":hashlib.sha256(SPARQL_API.encode()).hexdigest(),
            "attestation":attestation if valid else None,
            "scope":"Actual release metadata; content digest is an operator attestation of an externally verified frozen export, not a live graph-content hash."}

# Phase F: computation in SkosmosAPI, transparent MCP transport.
SEMANTIC_API = os.getenv("SEMANTIC_API", FLASK_API.rsplit("/", 1)[0] + "/semantic")

def _semantic(operation: str, inputs: dict) -> dict:
    token = os.getenv("SEMANTIC_API_TOKEN")
    headers={"X-Semantic-Token": token} if token else {}
    try:
        response=requests.post(SEMANTIC_API.rstrip("/")+"/"+operation, json=inputs, headers=headers, timeout=(5,140))
        response.raise_for_status()
        result=response.json()
    except Exception:
        # Never invent a service UUID or numerical result.
        return {"status":"NOT_CHECKED","reason":"Semantic API unavailable or request rejected","operation":operation,"inputs":inputs}
    if not isinstance(result,dict) or result.get("operation")!=operation or result.get("inputs")!=inputs or not result.get("response_id"):
        return {"status":"NOT_CHECKED","reason":"Invalid or mismatched semantic API response","operation":operation,"inputs":inputs}
    return result

@mcp.tool()
def getSemanticModelInfo() -> dict:
    """Get actual configured embedding model, revision, package versions and availability."""
    return _semantic("model-info",{})

@mcp.tool()
def calculateTextSimilarity(text_a: str, text_b: str) -> dict:
    """Compute real multilingual embedding cosine similarity; not probability of equivalence. Do not send sensitive/raw observation values."""
    return _semantic("text-similarity",{"text_a":text_a,"text_b":text_b})

@mcp.tool()
def getConceptHierarchy(uri: str, graph: str, max_depth: int=12) -> dict:
    """Retrieve actual direct SKOS hierarchy from the specified named graph. Incomplete traversal is NOT_CHECKED."""
    return _semantic("hierarchy",{"uri":uri,"graph":graph,"max_depth":max_depth})

@mcp.tool()
def calculateConceptDistance(uri_a: str, graph_a: str, uri_b: str, graph_b: str, max_depth: int=12, include_ic: bool=False) -> dict:
    """Calculate ancestor path distance and Wu-Palmer; optional intrinsic Resnik and Lin. Cross-graph, cycles or incomplete closure do not yield invented scores."""
    return _semantic("distance",{"uri_a":uri_a,"graph_a":graph_a,"uri_b":uri_b,"graph_b":graph_b,"max_depth":max_depth,"include_ic":include_ic})

@mcp.tool()
def rankSemanticCandidates(query: str, candidates: list[dict]) -> dict:
    """Rank 1–25 actual returned search candidates by cosine. Each needs uri, graph, response_id, label, definition (or null), label_language, definition_language. No URI approval. Use context description without raw observations."""
    return _semantic("rank",{"query":query,"candidates":candidates})

@mcp.tool()
def searchSemanticConcepts(query: str, top_k: int=10) -> dict:
    """Optional exact vector search over an explicitly deployed frozen corpus index. NOT_CHECKED if not configured. Candidate results are not source-equivalence proof."""
    return _semantic("search",{"query":query,"top_k":top_k})

@mcp.tool()
def calculateSemanticMatrix(texts_a: list[str], texts_b: list[str] | None = None) -> dict:
    """Compute real cosine matrix of up to 20 unique source descriptions per axis. Null texts_b means square. No raw observation values or sensitive fields. Truncated pairs are null; no semantic equivalence claims."""
    return _semantic("matrix",{"texts_a":texts_a,"texts_b":texts_b})

if __name__ == "__main__":
    mcp.run(transport="streamable-http")

