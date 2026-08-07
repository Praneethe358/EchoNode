import os
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
from dotenv import load_dotenv

from app.cache import (
    init_redis_index, check_cache, save_to_cache, 
    simulate_cached_stream, get_stats
)

load_dotenv()
app = FastAPI(title="EchoNode API Gateway")
client = httpx.AsyncClient(timeout=60.0)

# Define Providers
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
# Gemini natively supports the OpenAI endpoint schema!
GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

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

async def forward_to_provider(body: dict, url: str, api_key: str, is_streaming: bool):
    """Handles the actual HTTP request to the LLM provider."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    if is_streaming:
        req = client.build_request("POST", url, json=body, headers=headers)
        res = await client.send(req, stream=True)
        res.raise_for_status() 
        return res
    else:
        res = await client.post(url, json=body, headers=headers)
        res.raise_for_status()
        return res

@app.post("/v1/chat/completions")
async def proxy_chat_completion(request: Request):
    try:
        body = await request.json()
        is_streaming = body.get("stream", False)
        messages = body.get("messages", [])
        user_prompt = messages[-1].get("content", "") if messages else ""

        # 1. Semantic Cache Check
        cached_response = await check_cache(user_prompt)
        if cached_response:
            if is_streaming:
                return StreamingResponse(simulate_cached_stream(cached_response), media_type="text/event-stream")
            return JSONResponse({"choices": [{"message": {"role": "assistant", "content": cached_response}}]})

        # 2. Primary Routing (OpenAI)
        try:
            res = await forward_to_provider(body, OPENAI_URL, os.getenv("OPENAI_API_KEY"), is_streaming)
            provider_used = "OpenAI"
        except httpx.HTTPStatusError as e:
            print(f"⚠️ Primary provider failed ({e.response.status_code}). Falling back to Gemini...")
            
            # 3. Fallback Routing (Gemini)
            # Swap the model name to a Gemini equivalent before sending
            body["model"] = "gemini-3.5-flash" 
            try:
                res = await forward_to_provider(body, GEMINI_OPENAI_URL, os.getenv("GEMINI_API_KEY"), is_streaming)
                provider_used = "Gemini"
            except Exception as fallback_e:
                raise HTTPException(status_code=502, detail="Both primary and fallback providers failed.")

        # 4. Return and Cache 
        if not is_streaming:
            res_data = res.json()
            await save_to_cache(user_prompt, res_data["choices"][0]["message"]["content"])
            return res_data
        else:
            return StreamingResponse(
                stream_and_cache_provider_response(res, user_prompt),
                media_type="text/event-stream"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
