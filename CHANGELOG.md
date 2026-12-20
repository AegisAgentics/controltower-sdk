# Changelog

All notable changes to `aegis-controltower` are documented in this file.

## Unreleased

- Added the MIT license and public package project links.

- Added retained-original metadata, bounded range reads, and integrity-checked streaming through
  `content.original`, `content.original_range`, and `content.iter_original` on sync and async clients.
- Changed the default SDK API endpoint to `https://api.3.aegisagentics.com` and agent gateway to
  `https://mcp.3.aegisagentics.com`; explicit deployment configuration still takes precedence.
- Documented GitHub installs pinned to commits and GitHub Release distribution assets instead of
  PyPI publishing.

## 0.1.0 - 2026-08-13

- Added typed synchronous and asynchronous clients for the versioned SDK GraphQL API.
- Added collections, content ingestion and streaming file upload, retrieval, web, members, and groups resources.
- Added typed errors, bounded retries, request IDs, pagination, polling, and secret redaction.
- Collection archival is intentionally not part of this SDK release; use the portal for that workflow.
