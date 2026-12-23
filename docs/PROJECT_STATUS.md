# EchoNode

## Architecture and current behavior

app/main.py proxies POST /v1/chat/completions and streams responses. app/cache.py manages Redis search and the cached stream path.

## Interfaces, data and deployment

Use Redis Stack with search support. Compose points REDIS_URL at redis-stack:6379. Prepare a local .env from .env.example before starting docker compose up --build.

## Troubleshooting

For a startup failure check Redis index initialization and the API logs. GET /stats should respond on port 8000. Compare a repeated synthetic prompt with the initial response.

## Next validation

Add deterministic stream replay tests with a fake provider and isolated Redis.

## Local workflow

Run `make help` at the repository root for the available commands. Use `make doctor` to check prerequisites and `make check` for local validation. A source backup made with `make backup` includes committed Git history only. Keep separate copies of uncommitted files and private runtime data.
