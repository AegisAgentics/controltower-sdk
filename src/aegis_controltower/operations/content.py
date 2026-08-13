"""Version-controlled GraphQL documents for content operations."""

_CONTENT_FIELDS = """
id
collectionId
title
status
sourceType
sourceUri
resourceUri
bestEvidenceUri
snippet
score
fileType
size
latestPipelineRunId
""".strip()

LIST_CONTENTS = f"""
query ListContents($collectionIds: [ID!], $first: Int!, $after: String) {{
  contents(collectionIds: $collectionIds, first: $first, after: $after) {{
    items {{ {_CONTENT_FIELDS} }}
    pageInfo {{ endCursor hasNextPage }}
    totalCount
  }}
}}
""".strip()

SEARCH_CONTENTS = f"""
query SearchContents(
  $query: String!
  $collectionIds: [ID!]
  $searchType: ContentSearchType!
  $first: Int!
) {{
  searchContents(
    query: $query
    collectionIds: $collectionIds
    searchType: $searchType
    first: $first
  ) {{
    items {{ {_CONTENT_FIELDS} }}
    pageInfo {{ endCursor hasNextPage }}
    totalCount
  }}
}}
""".strip()

GET_CONTENT = f"""
query GetContent($id: ID!) {{
  content(id: $id) {{ {_CONTENT_FIELDS} }}
}}
""".strip()

GET_CONTENT_RESOURCE = """
query GetContentResource($id: ID!, $chunkId: ID) {
  contentResource(id: $id, chunkId: $chunkId) {
    contentId
    collectionId
    title
    resourceUri
    sourceUri
    mimeType
    text
    selectedChunkId
  }
}
""".strip()

GET_CONTENT_STATUS = """
query GetContentStatus($id: ID!) {
  contentStatus(id: $id) {
    contentId
    status
    done
    pipelineRun {
      id
      organizationId
      collectionId
      contentId
      attempt
      status
      currentStage
      traceId
      correlationId
      stageStatuses { stage status message details }
    }
  }
}
""".strip()

IS_CONTENT_DONE = """
query IsContentDone($id: ID!) {
  isContentDone(id: $id) { result }
}
""".strip()

INGEST_TEXT = """
mutation IngestText($input: IngestTextInput!) {
  ingestText(input: $input) {
    accepted code message contentId pipelineRunId tracking
  }
}
""".strip()

INGEST_URI = """
mutation IngestUri($input: IngestUriInput!) {
  ingestUri(input: $input) {
    accepted code message contentId pipelineRunId tracking
  }
}
""".strip()

REQUEST_FILE_UPLOAD = """
mutation RequestFileUpload($input: RequestFileUploadInput!) {
  requestFileUpload(input: $input) {
    accepted code message uploadId uploadUrl uploadToken expiresAt method maxBytes
  }
}
""".strip()

INGEST_FILE_REFERENCE = """
mutation IngestFileReference($input: IngestFileReferenceInput!) {
  ingestFileReference(input: $input) {
    accepted code message contentId pipelineRunId tracking
  }
}
""".strip()

RETRY_FAILED_CONTENT = """
mutation RetryFailedContent($input: RetryFailedContentInput!) {
  retryFailedContent(input: $input) {
    accepted code message contentId pipelineRunId tracking
  }
}
""".strip()

__all__ = [
    "GET_CONTENT",
    "GET_CONTENT_RESOURCE",
    "GET_CONTENT_STATUS",
    "INGEST_FILE_REFERENCE",
    "INGEST_TEXT",
    "INGEST_URI",
    "IS_CONTENT_DONE",
    "LIST_CONTENTS",
    "REQUEST_FILE_UPLOAD",
    "RETRY_FAILED_CONTENT",
    "SEARCH_CONTENTS",
]
