#!/usr/bin/env python3
"""
AIOS Vector Memory Engine — ChromaDB-powered semantic memory
Provides true semantic search across all past interactions, knowledge, and context.

Features:
  - Embedding-based similarity search (not just keyword matching)
  - Automatic collection management (conversations, knowledge, code, actions)
  - Hybrid search: vector similarity + metadata filtering
  - Persistent storage in ~/.aios/memory/chroma/
  - Integration with existing MemoryEngine for seamless upgrade
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.memory.vector")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
CHROMA_DIR = AIOS_DIR / "memory" / "chroma"
CHROMA_DIR.mkdir(parents=True, exist_ok=True)


class VectorMemoryEngine:
    """
    ChromaDB-backed vector memory for semantic search.
    Replaces keyword-only search with true embedding-based retrieval.
    """

    COLLECTIONS = {
        "conversations": "Past conversations and interactions",
        "knowledge": "Facts, concepts, and learned information",
        "code": "Code snippets and solutions",
        "actions": "Autonomous actions and their outcomes",
        "preferences": "User preferences and patterns",
    }

    def __init__(self, embedding_model: str = None):
        self.embedding_model = embedding_model or "nomic-embed-text"
        self._client = None
        self._collections = {}
        self._available = False
        self._init_chroma()

    def _init_chroma(self):
        """Initialize ChromaDB client and collections."""
        try:
            import chromadb
            self._client = chromadb.PersistentClient(path=str(CHROMA_DIR))

            for name, desc in self.COLLECTIONS.items():
                try:
                    collection = self._client.get_or_create_collection(
                        name=name,
                        metadata={"description": desc, "created": datetime.now().isoformat()},
                    )
                    self._collections[name] = collection
                    logger.info(f"Vector collection ready: {name} ({collection.count()} items)")
                except Exception as e:
                    logger.warning(f"Failed to create collection {name}: {e}")

            self._available = True
            logger.info(f"Vector memory engine initialized at {CHROMA_DIR}")

        except Exception as e:
            logger.warning(f"ChromaDB initialization failed: {e}")
            logger.info("Vector memory disabled — falling back to keyword search")

    def store(self, collection: str, content: str, metadata: dict = None,
              doc_id: str = None) -> Optional[str]:
        """
        Store content with automatic embedding.

        Args:
            collection: One of the predefined collections or custom
            content: The text to embed and store
            metadata: Additional metadata for filtering
            doc_id: Optional unique ID (auto-generated if None)

        Returns:
            The document ID, or None if failed
        """
        if not self._available:
            return None

        try:
            coll = self._collections.get(collection)
            if not coll:
                coll = self._client.get_or_create_collection(name=collection)
                self._collections[collection] = coll

            doc_id = doc_id or f"{collection}_{datetime.now().timestamp()}"

            meta = metadata or {}
            meta["timestamp"] = meta.get("timestamp", datetime.now().isoformat())
            meta["content_preview"] = content[:100]

            coll.upsert(
                documents=[content],
                metadatas=[meta],
                ids=[doc_id],
            )
            return doc_id

        except Exception as e:
            logger.warning(f"Vector store failed ({collection}): {e}")
            return None

    def search(self, collection: str, query: str, limit: int = 5,
               metadata_filter: dict = None) -> list[dict]:
        """
        Semantic search — finds most similar documents to the query.

        Args:
            collection: Which collection to search
            query: The search query (will be embedded)
            limit: Max results to return
            metadata_filter: Optional metadata filter (e.g., {"source": "conversation"})

        Returns:
            List of dicts with id, content, metadata, and distance
        """
        if not self._available:
            return []

        try:
            coll = self._collections.get(collection)
            if not coll:
                return []

            kwargs = {
                "query_texts": [query],
                "n_results": min(limit, coll.count() or limit),
            }

            if metadata_filter and coll.count() > 0:
                kwargs["where"] = metadata_filter

            results = coll.query(**kwargs)

            if not results["ids"] or not results["ids"][0]:
                return []

            items = []
            for i in range(len(results["ids"][0])):
                items.append({
                    "id": results["ids"][0][i],
                    "content": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "distance": results["distances"][0][i] if results.get("distances") else None,
                })
            return items

        except Exception as e:
            logger.warning(f"Vector search failed ({collection}): {e}")
            return []

    def search_all(self, query: str, limit: int = 3,
                   collections: list = None) -> list[dict]:
        """
        Search across all collections and return combined results.

        Args:
            query: The search query
            limit: Max results per collection
            collections: Specific collections to search (None = all)

        Returns:
            Combined results from all searched collections
        """
        if not self._available:
            return []

        target = collections or list(self.COLLECTIONS.keys())
        all_results = []

        for coll_name in target:
            results = self.search(coll_name, query, limit=limit)
            for r in results:
                r["collection"] = coll_name
            all_results.extend(results)

        all_results.sort(key=lambda x: x.get("distance", 999))
        return all_results[:limit * len(target)]

    def delete(self, collection: str, doc_id: str) -> bool:
        """Delete a specific document by ID."""
        if not self._available:
            return False
        try:
            coll = self._collections.get(collection)
            if coll:
                coll.delete(ids=[doc_id])
                return True
        except Exception as e:
            logger.warning(f"Vector delete failed: {e}")
        return False

    def count(self, collection: str = None) -> dict:
        """Get item counts for collections."""
        if not self._available:
            return {}
        if collection:
            coll = self._collections.get(collection)
            return {collection: coll.count() if coll else 0}
        return {name: coll.count() for name, coll in self._collections.items()}

    def status(self) -> dict:
        return {
            "available": self._available,
            "collections": self.count(),
            "embedding_model": self.embedding_model,
            "storage_path": str(CHROMA_DIR),
        }
