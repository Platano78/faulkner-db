# Installation

The normal install (FalkorDB in Docker on this machine, the MCP server in a Python venv) is the
**Quick Start in [README.md](README.md)**. AI agents should follow [AGENTS.md](AGENTS.md). This
file covers the other cases.

## FalkorDB on another host

The MCP server only needs to reach FalkorDB. If it runs on another machine, skip
`docker compose up` here, install the Python side as in the README, and set the connection in
the environment of whatever starts the server (your MCP client's `env` block, or your shell):

```bash
export FALKORDB_HOST=db-host.example FALKORDB_PORT=6380 FALKORDB_PASSWORD=...
venv/bin/python scripts/smoke_test.py
```

The compose file publishes FalkorDB on `127.0.0.1` only. To reach it from another machine,
use an SSH tunnel (`ssh -N -L 6380:127.0.0.1:6380 db-host.example`, then
`FALKORDB_HOST=localhost`) rather than publishing the port on the network: FalkorDB has one
shared password and no TLS.

## Health checks and backups (optional)

`scripts/health_check.py` is a read-only report on the graph (node and edge counts, degree
outliers):

```bash
set -a; . docker/.env; set +a
venv/bin/python scripts/health_check.py            # human-readable
venv/bin/python scripts/health_check.py --json     # machine-readable
```

The scheduled scripts read their credentials from a file outside the repository, so they do
not depend on `docker/.env`:

```bash
mkdir -p ~/.config/faulkner-health
cat > ~/.config/faulkner-health/env <<'EOF'
FALKORDB_HOST=localhost
FALKORDB_PORT=6380
FALKORDB_PASSWORD=YOUR_PASSWORD_HERE
EOF
chmod 600 ~/.config/faulkner-health/env
```

- `scripts/run-health-check.sh` runs `health_check.py` with that file. The systemd user units
  `scripts/faulkner-health-graph.{service,timer}` run it every 6 hours. Install them from the
  clone (the `sed` fills in the clone's path):

  ```bash
  mkdir -p ~/.config/systemd/user
  sed "s#/path/to/faulkner-db#$PWD#g" scripts/faulkner-health-graph.service > ~/.config/systemd/user/faulkner-health-graph.service
  cp scripts/faulkner-health-graph.timer ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable --now faulkner-health-graph.timer
  ```

- `scripts/backup-faulkner.sh` and `scripts/health-check-faulkner.sh` are written for a stack
  on **another** host: they reach it over ssh (`FALKORDB_HOST` from the file above) and run
  `docker` there. They use a dedicated key without a passphrase, because cron has no ssh-agent:

  ```bash
  ssh-keygen -t ed25519 -N "" -f ~/.config/faulkner-health/ssh_key
  ssh-copy-id -i ~/.config/faulkner-health/ssh_key.pub db-host.example
  ```

  `FAULKNER_SSH_KEY` overrides the key path and `FAULKNER_BACKUP_DIR` the backup folder
  (default `backups/` in the clone). The backup triggers `BGSAVE`, copies the `.rdb` file and
  checks it before keeping it. For a stack on this machine, the README's Troubleshooting section
  shows a one-line local backup instead.
