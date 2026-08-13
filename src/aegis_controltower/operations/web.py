"""Version-controlled GraphQL web search documents."""
# ruff: noqa: E501

WEB_SEARCH = """query WebSearch($collectionId: ID!, $query: String!, $maxResults: Int!) { webSearch(collectionId: $collectionId, query: $query, maxResults: $maxResults) { results { uri title text score } } }"""
