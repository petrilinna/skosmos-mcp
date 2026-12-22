"""Offline regression with mock Fuseki/Flask responses; no production requests."""
import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
class FakeMCP:
    def __init__(self,*args,**kwargs):pass
    def tool(self):return lambda f:f
def load_server():
    fake=types.ModuleType("mcp.server.fastmcp");fake.FastMCP=FakeMCP
    requests=types.ModuleType("requests");requests.get=lambda *a,**k:None;requests.post=lambda *a,**k:None
    with patch.dict(sys.modules,{"mcp.server.fastmcp":fake,"requests":requests}):
        spec=importlib.util.spec_from_file_location("server",Path(__file__).with_name("server.py"))
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod
class Response:
    def __init__(self,data):self.data=data
    def raise_for_status(self):pass
    def json(self):return self.data
def rows(*rows):return Response({"results":{"bindings":list(rows)}})
def binding(v,lang=None):return {"value":v,**({"xml:lang":lang} if lang is not None else {})}
class Test(unittest.TestCase):
    def setUp(self):self.s=load_server()
    def test_exact_definition_order(self):
        r={"term":binding("wheat"),"graph":binding("g"),"concept":binding("u"),"label":binding("wheat","en"),"predicate":binding("http://www.w3.org/2004/02/skos/core#prefLabel")}
        first={**r,"definition":binding("Z definition","en")};second={**r,"definition":binding("A definition","en")}
        self.s.requests.post=lambda *a,**kw:rows(first,second)
        one=self.s.searchExact("wheat")
        self.s.requests.post=lambda *a,**kw:rows(second,first)
        two=self.s.searchExact("wheat")
        self.assertEqual(one["results"],two["results"])
        self.assertEqual(one["results"][0]["definition"],"A definition")
        self.assertEqual(len(one["results"][0]["definitions"]),2)
        self.assertNotEqual(one["response_id"],two["response_id"])
    def test_snapshot_without_attestation(self):
        self.s.requests.post=lambda *a,**kw:rows({"graph":binding("g")})
        with patch.dict(os.environ,{},clear=True):r=self.s.getVocabularySnapshot()
        self.assertEqual(r["snapshot_status"],"RELEASE_METADATA_ONLY")
        self.assertIsNone(r["vocabulary_snapshot"])
        with patch.dict(os.environ,{"VOCABULARY_IMMUTABLE":"true","VOCABULARY_SNAPSHOT_SHA256":"a"*64,"VOCABULARY_RELEASE_METADATA_SHA256":r["release_metadata_sha256"],"VOCABULARY_SNAPSHOT_ATTESTATION":"mock"},clear=True):
            self.assertEqual(self.s.getVocabularySnapshot()["snapshot_status"],"ATTESTED_IMMUTABLE")
    def test_search_concepts_response_id(self):
        self.s.requests.get=lambda *a,**kw:Response([{"uri":"u","definition":"mock"}])
        r=self.s.searchConcepts("wheat")
        self.assertTrue(r["response_id"])
        self.assertEqual(r["results"][0]["definition"],"mock")
    def test_semantic_proxy_preserves_response(self):
        inp={"text_a":"kala","text_b":"ahven"}
        response={"operation":"text-similarity","inputs":inp,"response_id":"synthetic-server-id","result":{"status":"MEASURED","similarity":0.8}}
        def request(url,**kwargs):
            self.assertTrue(url.endswith("/text-similarity"))
            self.assertEqual(kwargs["json"],inp)
            return Response(response)
        self.s.requests.post=request
        self.assertEqual(self.s.calculateTextSimilarity(**inp),response)
    def test_matrix_proxy(self):
        inp={"texts_a":["fish","volcano"],"texts_b":None}
        response={"operation":"matrix","inputs":inp,"response_id":"synthetic","result":{"status":"MEASURED","matrix":[[1,0],[0,1]]}}
        def request(url,**kwargs):
            self.assertTrue(url.endswith("/matrix"));self.assertEqual(kwargs["json"],inp);return Response(response)
        self.s.requests.post=request
        self.assertEqual(self.s.calculateSemanticMatrix(inp["texts_a"]),response)
        self.s.requests.post=lambda *a,**kw: (_ for _ in ()).throw(RuntimeError("synthetic transport error"))
        self.assertEqual(self.s.calculateSemanticMatrix(inp["texts_a"])["status"],"NOT_CHECKED")
    def test_unavailable_semantic_proxy(self):
        self.s.requests.post=lambda *a,**kw: (_ for _ in ()).throw(RuntimeError("synthetic transport error"))
        r=self.s.calculateConceptDistance("https://x/a","https://x/g","https://x/b","https://x/g")
        self.assertEqual(r["status"],"NOT_CHECKED")
        self.assertNotIn("response_id",r)
    def test_mismatched_response_rejected(self):
        self.s.requests.post=lambda *a,**kw:Response({"operation":"wrong","inputs":{},"response_id":"wrong"})
        self.assertEqual(self.s.getSemanticModelInfo()["status"],"NOT_CHECKED")
if __name__=="__main__":unittest.main()
