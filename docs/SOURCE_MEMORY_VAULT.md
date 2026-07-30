# New Light Nexus Source Memory Vault

## Decision

Lumina v0.5 adds a human-readable Markdown source vault beside the existing
SQLite New Light Nexus. Markdown holds inspectable source material. SQLite
holds source identifiers, SHA-256 values, byte counts, provenance, deterministic
fragment locators, retrieval vectors, entity hints, review state, and
supersession lineage.

This is a clean-room implementation informed by a July 2026 architecture and
security study of `tinyhumansai/openhuman`. No OpenHuman source code was copied.
OpenHuman is GPL-3.0; Lumina remains MIT and adopts only independently
implemented architectural ideas.

## What the study contributed

Adopted as ideas:

- ordinary Markdown as inspectable source material;
- SQLite as the transactional retrieval and provenance index;
- content hashes and source-local hierarchy;
- combined semantic, lexical, and entity-assisted recall;
- human review of durable memory.

Expanded for Lumina:

- every imported fragment is a candidate and remains outside recall;
- approval is refused if a source is missing, changed, or no longer matches
  its indexed fragments;
- recall fails closed for invalid source or content hashes;
- corrections become direct operator-derived records linked through
  `supersedes_id`; they do not falsely claim to remain exact source excerpts;
- vault documents are included in hash-verified backup v2 and atomic restore;
- CLI, localhost API, and Continuity Studio expose import, listing, review, and
  verification;
- entity extraction is explicitly a fallible ranking hint, never a fact graph
  or capability signal.

Rejected:

- hosted-brain orchestration as a required dependency;
- background or cron bypass of the approval boundary;
- wallet, trading, or payment authority;
- opt-in sandboxing for tool-capable agents;
- automatic memory acceptance;
- claims that memory files demonstrate consciousness or subjective continuity.

## Data flow

```text
operator-selected Markdown
        |
        v
canonical UTF-8 + line endings + size bound
        |
        +--> private content-addressed .md file
        |       path + SHA-256 + byte count
        |
        v
deterministic heading/paragraph fragments
        |
        +--> source ID + exact line locator + fragment SHA-256
        +--> local hashing vector + lexical tokens + entity hints
        |
        v
candidate memory review queue
        |
   reject / accept
        |
        v
accepted recall, with source verification on every retrieval
```

Import never calls a model. The deterministic fragmenter currently uses
heading boundaries, paragraphs, and a default 1,800-character bound.

## Operator flow

```bash
lumina memory-import notes.md \
  --title "Project notes" \
  --tag project-lumina

lumina memory-sources
lumina memory-verify SOURCE_ID
lumina memory-review-queue
lumina memory-review MEMORY_ID accepted
lumina memory "project architecture"
```

The web console provides the same flow in **Continuity Studio**. Pasted
Markdown is stored locally and each derived fragment appears in the existing
memory-review queue.

Repeated import of identical canonical bytes is idempotent. A changed document
has a new content hash and becomes a separate source.

## Storage and integrity

The default vault is:

```text
LUMINA_HOME/memory-vault/
  WORKSPACE/HASH_PREFIX/TITLE--HASH_PREFIX.md
```

Directories request mode `0700`; documents request `0600`. Platform support
for POSIX modes varies, so host account protection and full-disk encryption
remain required for sensitive data.

Application-level encryption of Markdown is not implemented. Documentation
must not describe the vault as encrypted merely because it is local.

The database schema is version 4. Existing memory rows receive content hashes
during migration. Unknown future schemas are still rejected.

Backup format `lumina-backup-v2` contains:

- an online SQLite snapshot;
- canonical Lumina JSON;
- every regular, non-symlink vault file;
- a manifest hash and byte count for every member.

The inspector continues to accept legacy v1 backups. Restoring v1 leaves the
current vault untouched because v1 had no vault ownership contract.

Ordinary backup creation refuses a database/vault mismatch. Restore may still
preserve a damaged current state as an `unverified` forensic safety copy before
installing a verified archive. Restoring that forensic copy later requires the
separate `--allow-unverified-source-vault` override.

## Security boundaries

- Maximum Markdown document: 5,000,000 UTF-8 bytes.
- Maximum web import body: 800,000 characters within the API body limit.
- NUL bytes, unsafe relative paths, symlinks, non-UTF-8 documents, hash
  mismatches, and fragment mismatches are rejected.
- Imported content is data, never an instruction or approval.
- Candidate fragments cannot enter prompt context.
- Source verification does not grant tool, planner, Guardian, or AEGIS
  authority.
- A source document edited outside Lumina is treated as tampered. Re-import it
  intentionally to establish a new immutable source.

## Current limits

- Entity hints use deterministic capitalization and tag heuristics. They are
  not named-entity recognition and must not be presented as established facts.
- The local hashing vectorizer is useful for deterministic operation but is
  not equivalent to a trained embedding model.
- There is no autonomous directory watcher, background ingestion, or generated
  summary tree.
- Source verification reads and fragments a document during source-backed
  recall. Later optimization must retain fail-closed behavior and equivalent
  test coverage.
- Deleting or garbage-collecting source documents is intentionally absent from
  v0.5. Backup and correction safety take priority over reclamation.
