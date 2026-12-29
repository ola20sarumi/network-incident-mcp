"""Find past incidents that look like a new problem (the retrieval step of RAG).

How it works:
1. Each past incident's title and symptoms are turned into an embedding: a list
   of numbers that captures the meaning of the text. The root cause is left out on
   purpose, because the agent describes symptoms, not causes.
2. The embeddings are stored in an in-memory ChromaDB collection.
3. A new description is embedded the same way, and ChromaDB returns the incidents
   whose embeddings are closest (cosine similarity, from 0 to 1).

The index is built from the database the first time it is needed (30 incidents
take well under a second to embed), so there is no separate index file that could
go out of date.

The heavy libraries (chromadb, sentence-transformers) are optional. They are
imported only when an index is built, so the rest of the server works without them.
This module does not import MCP.
"""

import os
import sqlite3
import threading
import uuid
import zlib
from collections.abc import Callable, Sequence

from typing_extensions import TypedDict

from network_incident_mcp.validation import ValidationError, validate_limit

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
# The exact Hugging Face commit of the model. Pinning it means the files can't change
# without us noticing: results stay the same and no unreviewed files are downloaded.
# To upgrade, change this hash, run the tests, and update the cache key in CI.
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DEFAULT_TOP_K = 3
MAX_TOP_K = 10
DESCRIPTION_MIN_LENGTH = 3
DESCRIPTION_MAX_LENGTH = 1000

# Turns a list of texts into a list of embeddings (one list of floats per text).
EmbedFunction = Callable[[Sequence[str]], list[list[float]]]


class RagUnavailableError(Exception):
    """The optional RAG libraries or the embedding model could not be loaded."""


class SimilarIncident(TypedDict):
    incident_id: str
    similarity: float
    title: str
    severity: str
    site_id: str
    device_ids: list[str]
    opened_at: str
    symptoms: str
    root_cause: str
    resolution: str


class SimilarIncidents(TypedDict):
    description: str
    model: str
    sources: list[str]  # incident IDs of the results, most similar first
    results: list[SimilarIncident]
    note: str


NOTE = (
    "Past incidents are hints, not proof. A similar incident suggests what to check; "
    "confirm the cause in the current alarms and logs."
)


def validate_description(value: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("description must be a string.")
    cleaned = " ".join(value.split())  # collapse runs of spaces and newlines
    if len(cleaned) < DESCRIPTION_MIN_LENGTH:
        raise ValidationError(
            "description is too short. Describe the symptoms, e.g. "
            "'several switches at HQ are unreachable'."
        )
    if len(cleaned) > DESCRIPTION_MAX_LENGTH:
        raise ValidationError(f"description must be at most {DESCRIPTION_MAX_LENGTH} characters.")
    return cleaned


def _incident_text(title: str, symptoms: str) -> str:
    """The text that is embedded for each past incident."""
    return f"{title}. {symptoms}"


class IncidentIndex:
    """An in-memory vector index of all past incidents."""

    def __init__(self, conn: sqlite3.Connection, embed: EmbedFunction, model_name: str) -> None:
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError as exc:
            raise RagUnavailableError(
                "Similar-incident search needs the optional RAG libraries. "
                "Install them with: uv sync --extra rag"
            ) from exc

        self.embed = embed
        self.model_name = model_name

        rows = conn.execute(
            "SELECT incident_id, title, severity, site_id, opened_at, symptoms, root_cause,"
            " resolution FROM incidents ORDER BY incident_id"
        ).fetchall()
        devices: dict[str, list[str]] = {}
        for incident_id, device_id in conn.execute(
            "SELECT incident_id, device_id FROM incident_devices ORDER BY incident_id, device_id"
        ):
            devices.setdefault(incident_id, []).append(device_id)

        self.incidents: dict[str, SimilarIncident] = {
            row[0]: {
                "incident_id": row[0],
                "similarity": 0.0,
                "title": row[1],
                "severity": row[2],
                "site_id": row[3],
                "device_ids": devices.get(row[0], []),
                "opened_at": row[4],
                "symptoms": row[5],
                "root_cause": row[6],
                "resolution": row[7],
            }
            for row in rows
        }

        # anonymized_telemetry=False: ChromaDB must not send usage data anywhere.
        client = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
        # In-memory ChromaDB clients in one process share their storage, so every
        # index gets its own collection name. Otherwise a second index would reuse
        # (and mix its data into) the first one's collection.
        self.collection = client.create_collection(
            f"past_incidents_{uuid.uuid4().hex}", metadata={"hnsw:space": "cosine"}
        )
        ids = list(self.incidents)
        texts = [
            _incident_text(self.incidents[i]["title"], self.incidents[i]["symptoms"]) for i in ids
        ]
        self.collection.add(ids=ids, embeddings=embed(texts), documents=texts)  # type: ignore[arg-type]

    def search(self, description: str, top_k: int = DEFAULT_TOP_K) -> SimilarIncidents:
        description = validate_description(description)
        top_k = validate_limit(top_k, MAX_TOP_K)

        found = self.collection.query(query_embeddings=self.embed([description]), n_results=top_k)  # type: ignore[arg-type]
        ids = found["ids"][0]
        distances = found["distances"][0] if found["distances"] else []

        results: list[SimilarIncident] = []
        for incident_id, distance in zip(ids, distances, strict=True):
            incident = dict(self.incidents[incident_id])
            # ChromaDB returns cosine *distance*; similarity is 1 - distance.
            incident["similarity"] = round(1.0 - float(distance), 3)
            results.append(incident)  # type: ignore[arg-type]

        return {
            "description": description,
            "model": self.model_name,
            "sources": [r["incident_id"] for r in results],
            "results": results,
            "note": NOTE,
        }


# --- The real embedding model ----------------------------------------------------


def load_sentence_transformer() -> EmbedFunction:
    """Load the local embedding model. The first call downloads it once (about 90 MB)."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RagUnavailableError(
            "Similar-incident search needs the optional RAG libraries. "
            "Install them with: uv sync --extra rag"
        ) from exc
    try:
        model = SentenceTransformer(
            MODEL_NAME,
            revision=MODEL_REVISION,
            device="cpu",
            trust_remote_code=False,  # never run code that comes with a downloaded model
        )
    except Exception as exc:  # network errors, a broken cache, ...
        raise RagUnavailableError(
            f"Could not load the embedding model {MODEL_NAME}. The first use downloads it "
            "from Hugging Face, so it needs internet once. Details: " + str(exc)
        ) from exc

    def embed(texts: Sequence[str]) -> list[list[float]]:
        vectors = model.encode(list(texts), normalize_embeddings=True)
        return [[float(x) for x in vector] for vector in vectors]

    return embed


# --- A tiny stand-in model for tests -----------------------------------------------


def word_hash_embed(texts: Sequence[str], dimensions: int = 256) -> list[list[float]]:
    """A crude, fast, dependency-free embedding: count hashed words, then normalise.

    Texts that share words get similar vectors. It has no real understanding of
    meaning, so it is used only to test the search logic without the 1 GB model.
    """
    vectors = []
    for text in texts:
        vector = [0.0] * dimensions
        for word in text.lower().replace(".", " ").replace(",", " ").split():
            vector[zlib.crc32(word.encode("utf-8")) % dimensions] += 1.0
        length = sum(x * x for x in vector) ** 0.5 or 1.0
        vectors.append([x / length for x in vector])
    return vectors


# --- One shared index for the server ------------------------------------------------

_index: IncidentIndex | None = None
_index_lock = threading.Lock()


def get_index(conn: sqlite3.Connection) -> IncidentIndex:
    """Return the server's index, building it on the first call.

    Tools run in worker threads, so a lock makes sure two first calls at the same
    time don't both build the index.
    """
    global _index
    with _index_lock:
        if _index is None:
            _index = IncidentIndex(conn, load_sentence_transformer(), MODEL_NAME)
        return _index
