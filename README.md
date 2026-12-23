# EchoNode

app/main.py proxies POST /v1/chat/completions and streams responses. app/cache.py manages Redis search and the cached stream path.

Run `make setup` and `make dev` after configuring the development environment.

Use Redis Stack with search support. Compose points REDIS_URL at redis-stack:6379. Prepare a local .env from .env.example before starting docker compose up --build.

## Maintenance

See the [project guide](docs/PROJECT_STATUS.md) for architecture, deployment checks, troubleshooting and the next validation step. Run `make help` for local commands.
