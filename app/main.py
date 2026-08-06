import os
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
from dotenv import load_dotenv

from app.cache import (
    init_redis_index, 
    check_cache, 
    save_to_cache, 
    simulate_cached_stream, 
    get_stats
)

load_dotenv()

app = FastAPI(title="EchoNode API Gateway")
client = httpx.AsyncClient()
OPENAI_URL = "https://api.openai.com/v1/chat/completions"

@app.on_event("startup")
async def startup_event():
    await init_redis_index()

@app.on_event("shutdown")
async def shutdown_event():
    await client.aclose()

@app.get("/stats")
async def fetch_telemetry():
    """Returns gateway performance metrics and cost savings."""
    return await get_stats()

async def stream_and_cache_provider_response(response: httpx.Response, user_prompt: str):
    """
    Passes chunks straight to the client in real-time while accumulating 
    the full response string in memory for cache storage.
    """
    assembled_chunks = []
    
    async for chunk in response.aiter_text():
        yield chunk
        
        # Parse SSE lines to collect text deltas
        for line in chunk.split("\n"):
            if line.startswith("data: ") and not line.startswith("data: [DONE]"):
                try:
                    data = json.loads(line[6:])
                    delta = data["choices"][0]["delta"].get("content", "")
                    if delta:
                        assembled_chunks.append(delta)
                except Exception:
                    pass

    # Save aggregated output to Redis once stream ends
    full_text = "".join(assembled_chunks)
    if full_text:
        await save_to_cache(user_prompt, full_text)

@app.post("/v1/chat/completions")
async def proxy_chat_completion(request: Request):
    try:
        body = await request.json()
        is_streaming = body.get("stream", False)
        
        messages = body.get("messages", [])
        if not messages:
            raise HTTPException(status_code=400, detail="No messages provided.")
        user_prompt = messages[-1].get("content", "")

        # 1. Check Semantic Cache
        cached_response = await check_cache(user_prompt)

        if cached_response:
            if is_streaming:
                return StreamingResponse(
                    simulate_cached_stream(cached_response),
                    media_type="text/event-stream"
                )
            else:
                return JSONResponse({
                    "choices": [{"message": {"role": "assistant", "content": cached_response}}],
                    "usage": {"total_tokens": 0, "echo_node_cache_hit": True}
                })

        # 2. Cache Miss - Forward Request
        headers = {
            "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
            "Content-Type": "application/json"
        }

        if is_streaming:
            req = client.build_request("POST", OPENAI_URL, json=body, headers=headers)
            res = await client.send(req, stream=True)
            return StreamingResponse(
                stream_and_cache_provider_response(res, user_prompt),
                media_type="text/event-stream"
            )
        else:
            res = await client.post(OPENAI_URL, json=body, headers=headers, timeout=60.0)
            res_data = res.json()
            llm_answer = res_data["choices"][0]["message"]["content"]
            await save_to_cache(user_prompt, llm_answer)
            return res_data

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
