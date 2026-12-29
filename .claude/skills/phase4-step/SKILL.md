---
name: phase4-step
description: Build one Phase 4 step (1 token counting, 2 embedding job, 3 hybrid search).
argument-hint: "[1|2|3]"
disable-model-invocation: true
---
Build only step $ARGUMENTS. Plan first and wait for my approval.

1. Chunker: count tokens, not words. Every chunk fits the nomic-embed-text input limit
   as configured in Ollama, including dense tables and unbroken text. Repeat table
   headers when splitting. Lose no text.
2. Worker job after approval: chunk the current version, embed with nomic-embed-text
   (prefix "search_document: "), save to document_chunks. Status
   approved_pending_index -> indexing -> indexed. Re-runs create no duplicates.
3. One database function combining vector and full-text search, filtered by project and
   current indexed versions. Queries use prefix "search_query: ". Test that unapproved,
   rejected and old versions never appear.
