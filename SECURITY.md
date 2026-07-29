# Security Policy

## Scope

Lumina is authorized only for local work and defense of systems the operator
owns or is explicitly authorized to administer.

## Report a vulnerability

Do not include credentials, private conversation data, personal identifiers,
or exploit payloads in a public issue. Use the repository host’s private
security-reporting channel when one is configured.

## Security boundaries

- The language model is untrusted and cannot grant itself a capability.
- Consequential tools require an expiring, exact-request, single-use approval.
- Workspace paths are canonicalized and constrained to configured roots.
- Project checks use fixed argument vectors and `shell=False`.
- Model-bridge redirects are disabled.
- Non-loopback web binding requires a console token of at least 24 characters.
- AEGIS privileged execution occurs only in a separately authenticated broker.
- Backup and release archives are path- and hash-verified before use.
- Candidate memories are excluded from recall until explicit review;
  corrections retain linked superseded history.
- Goal graphs are continuity records only and have no execution method or
  permission-granting authority.
- The supported VM runs Lumina non-root with no Linux capabilities, no host
  filesystem mount, SSH keys only, and a guest-loopback console.
- Guardian neural weights use bounded JSON shapes and hash-verified
  checkpoints; architecture changes and rollbacks require exact approval and
  active-base binding; neural output never grants action authority.

See `docs/THREAT_MODEL.md` for the full model and release-blocking cases.
