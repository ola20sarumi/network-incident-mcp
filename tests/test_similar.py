"""find_similar_incidents: the search logic, its errors and the real embedding model.

Most tests use word_hash_embed, a tiny stand-in for the model, so they are fast.
They still need chromadb (the optional "rag" extra) and are skipped without it.
The tests at the bottom load the real model and are skipped if it is not installed.
"""

import re
import sys
from pathlib import Path

import pytest
from mcp import Client

from network_incident_mcp import similar
from network_incident_mcp.queries import connect_read_only
from network_incident_mcp.server import mcp
from network_incident_mcp.validation import ValidationError

# =============================================================================
# The stand-in embedding (no extra needed)
# =============================================================================


def test_word_hash_embed_is_normalised_and_repeatable():
    first, second = similar.word_hash_embed(["power supply failed", "power supply failed"])
    assert first == second
    assert abs(sum(x * x for x in first) - 1.0) < 1e-9


def test_word_hash_embed_handles_empty_text():
    assert set(similar.word_hash_embed([""])[0]) == {0.0}


# =============================================================================
# Input checks (no extra needed)
# =============================================================================


def test_description_spaces_and_newlines_are_collapsed():
    assert similar.validate_description("  switch \n\n  down  ") == "switch down"


@pytest.mark.parametrize("bad", ["", "  ", "ab"])
def test_description_must_not_be_too_short(bad):
    with pytest.raises(ValidationError, match="too short"):
        similar.validate_description(bad)


def test_description_must_not_be_too_long():
    with pytest.raises(ValidationError, match="at most 1000"):
        similar.validate_description("x" * 1001)


def test_description_must_be_a_string():
    with pytest.raises(ValidationError, match="must be a string"):
        similar.validate_description(42)  # type: ignore[arg-type]  # wrong type on purpose


# =============================================================================
# Missing optional libraries (no extra needed)
# =============================================================================


def test_missing_chromadb_gives_install_instructions(monkeypatch, db_path):
    monkeypatch.setitem(sys.modules, "chromadb", None)  # makes "import chromadb" fail
    conn = connect_read_only(db_path)
    try:
        with pytest.raises(similar.RagUnavailableError, match="uv sync --extra rag"):
            similar.IncidentIndex(conn, similar.word_hash_embed, "test")
    finally:
        conn.close()


def test_missing_sentence_transformers_gives_install_instructions(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    with pytest.raises(similar.RagUnavailableError, match="uv sync --extra rag"):
        similar.load_sentence_transformer()


@pytest.mark.anyio
async def test_tool_reports_missing_rag_libraries_as_a_tool_error(server_db, monkeypatch):
    def unavailable():
        raise similar.RagUnavailableError("Install them with: uv sync --extra rag")

    monkeypatch.setattr(similar, "_index", None)
    monkeypatch.setattr(similar, "load_sentence_transformer", unavailable)
    async with Client(mcp) as client:
        result = await client.call_tool("find_similar_incidents", {"description": "switch down"})
    assert result.is_error is True
    assert "uv sync --extra rag" in result.content[0].text  # type: ignore[union-attr]


# =============================================================================
# Search logic with the stand-in embedding (needs chromadb)
# =============================================================================


def test_two_indexes_in_one_process_do_not_share_data(fake_rag, db_path):
    """Regression test: in-memory ChromaDB clients share storage within a process."""
    conn = connect_read_only(db_path)
    try:
        other = similar.IncidentIndex(
            conn, lambda texts: similar.word_hash_embed(texts, dimensions=64), "other"
        )
    finally:
        conn.close()
    assert other.collection.name != fake_rag.collection.name
    assert other.collection.count() == fake_rag.collection.count() == 30


def test_index_contains_every_past_incident(fake_rag, db):
    assert fake_rag.collection.count() == db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]


def test_results_are_sorted_and_sources_match(fake_rag):
    found = fake_rag.search("switches unreachable after power supply failure", top_k=5)
    scores = [r["similarity"] for r in found["results"]]
    assert len(scores) == 5
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= s <= 1.0 for s in scores)
    assert found["sources"] == [r["incident_id"] for r in found["results"]]


def test_an_incident_is_most_similar_to_its_own_text(fake_rag, db):
    incident_id, title, symptoms = db.execute(
        "SELECT incident_id, title, symptoms FROM incidents WHERE incident_id = 'INC-1005'"
    ).fetchone()
    found = fake_rag.search(f"{title}. {symptoms}", top_k=1)
    assert found["sources"] == [incident_id]
    assert found["results"][0]["similarity"] == pytest.approx(1.0, abs=0.001)


def test_results_carry_cause_fix_and_devices(fake_rag):
    result = fake_rag.search("firewall change broke the VPN", top_k=1)["results"][0]
    assert result["root_cause"] and result["resolution"]
    assert result["device_ids"]
    assert result["incident_id"].startswith("INC-")


def test_default_top_k_is_three(fake_rag):
    assert len(fake_rag.search("link flapping")["results"]) == 3


def test_top_k_can_return_up_to_ten(fake_rag):
    assert len(fake_rag.search("link flapping", top_k=10)["results"]) == 10


@pytest.mark.parametrize("bad", [0, 11, True, "3"])
def test_top_k_is_validated(fake_rag, bad):
    with pytest.raises(ValidationError):
        fake_rag.search("link flapping", top_k=bad)


def test_response_reminds_the_agent_to_confirm(fake_rag):
    found = fake_rag.search("link flapping")
    assert "hints, not proof" in found["note"]
    assert found["model"] == "word-hash-test"


def test_shared_index_is_built_only_once(monkeypatch, db_path):
    pytest.importorskip("chromadb")
    loads = []

    def fake_loader():
        loads.append(1)
        return similar.word_hash_embed

    monkeypatch.setattr(similar, "_index", None)
    monkeypatch.setattr(similar, "load_sentence_transformer", fake_loader)
    conn = connect_read_only(db_path)
    try:
        assert similar.get_index(conn) is similar.get_index(conn)
    finally:
        conn.close()
    assert loads == [1]


@pytest.mark.anyio
async def test_tool_works_through_an_mcp_client(server_db, fake_rag):
    async with Client(mcp) as client:
        result = await client.call_tool(
            "find_similar_incidents", {"description": "OSPF neighbor stuck", "top_k": 2}
        )
        bad = await client.call_tool("find_similar_incidents", {"description": "x", "top_k": 99})
    assert result.is_error is False
    assert len(result.structured_content["results"]) == 2
    assert bad.is_error is True


# =============================================================================
# The real embedding model (needs the full "rag" extra; downloads it once)
# =============================================================================


def test_model_revision_is_a_full_commit_hash():
    assert re.fullmatch(r"[0-9a-f]{40}", similar.MODEL_REVISION)


def test_ci_cache_key_matches_the_pinned_model_revision():
    path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
    if not path.exists():  # e.g. inside the Docker image, which leaves out .github
        pytest.skip("CI workflow not available here")
    assert f"hf-all-MiniLM-L6-v2-{similar.MODEL_REVISION}" in path.read_text("utf-8")


@pytest.fixture(scope="module")
def real_index(seeded):
    pytest.importorskip("sentence_transformers")
    conn = connect_read_only(seeded[0])
    try:
        return similar.IncidentIndex(conn, similar.load_sentence_transformer(), similar.MODEL_NAME)
    finally:
        conn.close()


# Symptoms of each planted fault in an engineer's own words - not the answer key -
# and a word from the title of the matching kind of past incident.
FAULT_DESCRIPTIONS = [
    (
        "F1",
        "Five access switches at HQ became unreachable at the same time and their uplinks "
        "went down",
        "power supply",
    ),
    (
        "F2",
        "Branch users cannot reach HQ. The IPsec VPN tunnel to HQ is down, but local "
        "internet still works",
        "firewall change",
    ),
    (
        "F3",
        "The WAN interface keeps going down and coming back up, and CRC errors keep increasing",
        "flapping",
    ),
    (
        "F4",
        "OSPF neighbor stuck in EXSTART and traffic is using a backup route with higher latency",
        "OSPF",
    ),
]


@pytest.mark.parametrize(
    ("fault", "description", "expected"), FAULT_DESCRIPTIONS, ids=[f[0] for f in FAULT_DESCRIPTIONS]
)
@pytest.mark.slow
def test_real_model_finds_the_right_kind_of_past_incident(real_index, fault, description, expected):
    top = real_index.search(description, top_k=1)["results"][0]
    assert expected.lower() in top["title"].lower(), f"{fault}: top result was {top['title']!r}"


@pytest.mark.slow
def test_real_model_scores_unrelated_text_lower(real_index):
    related = real_index.search("switches unreachable, power supply failed", top_k=1)
    unrelated = real_index.search("the coffee machine on floor three is broken", top_k=1)
    assert related["results"][0]["similarity"] > unrelated["results"][0]["similarity"]
