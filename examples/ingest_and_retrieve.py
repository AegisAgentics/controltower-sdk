"""Ingest text, wait for processing, then retrieve sources through the public SDK."""

from __future__ import annotations

import os

from aegis_controltower import ControlTower


def main() -> None:
    """Run a complete text-ingestion and source-retrieval example."""
    collection_name = os.environ.get("AEGIS_COLLECTION_NAME", "Engineering knowledge")
    with ControlTower() as client:
        collection = client.collections.create(
            name=collection_name,
            description="Created by the public SDK example.",
        )
        content = client.content.ingest_text(
            collection.id,
            "Tenant isolation is enforced by organization-scoped authorization.",
            title="Tenant isolation",
            wait=True,
        )
        print(f"Ingested content: {content.id}")

        result = client.retrieval.sources(
            "How is tenant isolation enforced?", collection_ids=[collection.id]
        )
        for source in result.sources:
            print(f"{source.title}: {source.citation}")


if __name__ == "__main__":
    main()
