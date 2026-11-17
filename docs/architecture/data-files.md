# Data Files

```
~/.config/prar/
└── config                  # Configuration file (env-file format)

~/.local/state/prar/
├── state.json              # State file - tracks reviewed PRs by SHA
└── conversations/          # Per-review LLM conversation transcripts

~/.cache/prar/
├── verified-tokens.json    # Token verification cache
└── repos/                  # Local git clones for diffing
```

The state file prevents duplicate reviews. A PR is only re-reviewed if the SHA changes.
