"""Authenticated result comparisons need only the registry and uploaded files."""
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.api.routes import create_app
from app.config import Settings


PATH = "/api/v1/result-imports"
TOKEN = {"Authorization": "Bearer " + "a" * 40}
HEADER = "#Gene_ID\tstart\tend\tsequence\tscore\n"
NATIVE = HEADER + "sample\t1\t9\tACDEFGHIK\t0.9\n"


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://user@127.0.0.1:1/test",
                        redis_url="redis://127.0.0.1:1", data_dir=tmp_path,
                        registry_path=Path(__file__).resolve().parents[2] / "registry/tools.yaml",
                        tokens={"test": "a" * 40})
    with TestClient(create_app(settings)) as api:
        yield api
    assert not list(tmp_path.iterdir())


def test_comparison_accepts_disabled_tools_and_keeps_native_evidence(client):
    assert client.get(PATH + "/formats").status_code == 401
    assert client.post(PATH, files={"epidope": ("x.csv", NATIVE)}).status_code == 401
    catalog = client.get(PATH + "/formats", headers=TOKEN).json()["formats"]
    assert len(catalog) == 20
    assert {f["id"] for f in catalog if f["native"]} == {"epidope", "bepipred3", "discotope3", "graphbepi", "scannet"}
    mapped = "protein,first,last,peptide,value\nsample,1,9,ACDEFGHIK,7.2\nsample,1,9,ACDEFGHIK,7.3\n"
    mapping = {"target": "protein", "start": "first", "end": "last", "sequence": "peptide",
               "score": "value", "table_type": "reported_candidates"}
    response = client.post(PATH, headers=TOKEN, data={"mappings": json.dumps({"abcpred": mapping}),
                           "versions": '{"abcpred":"research export v1"}'},
                           files={"epidope": ("native.csv", NATIVE), "abcpred": ("calls.csv", mapped)})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["files"][0]["sha256"] == hashlib.sha256(NATIVE.encode()).hexdigest()
    assert report["files"][1]["mapping"] == mapping
    assert report["files"][1]["version"] == "research export v1"
    candidate, = report["candidates"]
    assert candidate["methods"] == ["abcpred", "epidope"]
    assert candidate["sequence"] == "ACDEFGHIK"
    assert sorted(e["score"] for e in candidate["evidence"]) == [0.9, 7.2, 7.3]
    assert len(report["observations"]) == 3


def test_score_only_and_native_empty_tables(client):
    score_only = "Accession,Residue,BepiPred-3.0 score,BepiPred-3.0 linear epitope score\nsample,A,0.99,0.99\n"
    response = client.post(PATH, headers=TOKEN, files={
        "epidope": ("empty.csv", HEADER), "bepipred3": ("raw.csv", score_only),
    })
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["candidates"] == []
    observation, = report["observations"]
    assert observation["called"] is None and observation["score"] == 0.99
    assert report["files"][0]["rows"] == 0


def test_conflicting_coordinate_identity_rejects_batch(client):
    response = client.post(PATH, headers=TOKEN, files={"epidope": ("regions.csv", NATIVE), "abcpred": (
        "calls.csv", "target,start,end,sequence,called\nsample,1,9,LLLLLLLLL,true\n")})
    assert response.status_code == 422
    assert "sequence differs" in response.json()["detail"]


def test_mapped_variant_for_native_tool_and_discontinuous_identity(client):
    a = "target,residue_set,called\nsample,2;4;8,true\nsample,2;5;8,true\n"
    b = "target,residue_set,called\nsample,8;4;2,true\n"
    response = client.post(PATH, headers=TOKEN, data={"mappings": '{"epidope":{}}'},
                           files={"epidope": ("alternate.csv", a), "ellipro": ("clusters.csv", b)})
    assert response.status_code == 200, response.text
    report = response.json()
    assert [(c["members"], c["methods"]) for c in report["candidates"]] == [
        (["2", "4", "8"], ["ellipro", "epidope"]), (["2", "5", "8"], ["epidope"])]


def test_overlap_letters_checked_across_kinds(client):
    score_only = "target,start,sequence,score\nsample,4,R,2\n"
    response = client.post(PATH, headers=TOKEN, files={
        "epidope": ("native.csv", NATIVE), "abcpred": ("scores.csv", score_only)})
    assert response.status_code == 422
    assert "sequence differs at overlapping positions" in response.json()["detail"]


def test_sourced_target_ids_and_opposing_calls(client):
    files = {"graphbepi": ("chain.csv", "resn,score,is epitope\nA,0.9,True\n")}
    assert client.post(PATH, headers=TOKEN, files=files).status_code == 422
    response = client.post(PATH, headers=TOKEN, files=files, data={"targets": '{"graphbepi":"sample A"}'})
    assert response.status_code == 200, response.text
    candidate, = response.json()["candidates"]
    assert candidate["target"] == "sample A"
    files = {"abcpred": ("contradiction.csv", "target,start,called\nsample,1,1\nsample,1,0\n")}
    assert "contradictory" in client.post(PATH, headers=TOKEN, files=files).json()["detail"]


@pytest.mark.parametrize("files,data", [
    ([("madeup", ("a.csv", NATIVE))], {}),
    ([("epidope", ("a.csv", NATIVE)), ("epidope", ("b.csv", NATIVE))], {}),
    ([("epidope", ("a.csv", b"\xff"))], {}),
    ([("epidope", ("a.csv", NATIVE))], {"mappings": "[]"}),
    ([("epidope", ("a.csv", NATIVE))], {"mappings": '{"abcpred": {}}'}),
    ([("epidope", ("a.csv", NATIVE))], {"mappings": '{"epidope": {}}'}),
])
def test_bad_batches_return_no_partial_report(client, files, data):
    response = client.post(PATH, headers=TOKEN, files=files, data=data)
    assert response.status_code == 422
    assert "candidates" not in response.json()
