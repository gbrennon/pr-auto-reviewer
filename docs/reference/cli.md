# CLI Command Reference

The `prar` CLI uses grouped subcommands. Flat commands are not supported.

## Daemon

```text
prar daemon start
prar daemon stop
prar daemon restart
prar daemon status
prar daemon logs
```

These commands control or inspect the user-level `prar.service` systemd unit.

## Repositories

```text
prar repo add <platform>:<owner>/<name>
prar repo rm <platform>:<owner>/<name>
prar repo list
```

`repo add` validates the platform-qualified repository, adds it to the allowlist,
and prompts for optional manager and reviewer credentials. `repo rm` removes only
the allowlist entry; shared credentials are preserved.

## Reviews

```text
prar review run --repo <owner>/<name> --pr <number> [--force] [-v]
prar review watch [-i <seconds>] [-r <owner>/<name>] [--once] [-p <number>] [-v]
prar review commands --repo <owner>/<name> --pr <number> [-v]
prar review items --repo <owner>/<name> --pr <number> [-v]
```

`review run` performs one review. `review watch` runs the polling daemon.
`review commands` processes review commands posted to a pull request, and
`review items` lists the latest parsed review items.

## Configuration

```text
prar config set <name> <value>
prar config get <name>
prar config unset <name>
prar config list
prar config set-encryption-key
```

## Application and TUI

```text
prar app bootstrap
prar app clean
prar tui dashboard
```

Use `prar --help` and `prar <group> --help` for generated option details.
The parser help is maintained with the application and serves as the canonical
syntax source; this document provides the conceptual guide and examples.
