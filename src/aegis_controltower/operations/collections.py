"""Version-controlled GraphQL documents for collection operations."""

LIST_COLLECTIONS = """
query ListCollections($first: Int!, $after: String, $status: CollectionStatus!) {
  collections(first: $first, after: $after, status: $status) {
    items { id name description status }
    pageInfo { endCursor hasNextPage }
    totalCount
  }
}
""".strip()

GET_COLLECTION = """
query GetCollection($id: ID!) {
  collection(id: $id) { id name description status }
}
""".strip()

COLLECTION_READINESS = """
query CollectionReadiness($collectionId: ID!, $sourceType: String!, $mimeType: String) {
  collectionReadiness(
    collectionId: $collectionId
    sourceType: $sourceType
    mimeType: $mimeType
  ) {
    ready
    requiredOperations
    missingOperations
    missingSecretProviderKeyIds
    errorCodes
    bindings
  }
}
""".strip()

CREATE_COLLECTION = """
mutation CreateCollection($input: CreateCollectionInput!) {
  createCollection(input: $input) { id name description status }
}
""".strip()

UPDATE_COLLECTION = """
mutation UpdateCollection($input: UpdateCollectionInput!) {
  updateCollection(input: $input) { id name description status }
}
""".strip()

__all__ = [
    "COLLECTION_READINESS",
    "CREATE_COLLECTION",
    "GET_COLLECTION",
    "LIST_COLLECTIONS",
    "UPDATE_COLLECTION",
]
