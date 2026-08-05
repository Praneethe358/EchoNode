from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
import httpx
import os
from dotenv import load_dotenv

from app.cache import init_redis_index, check_cache, save_to_cache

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

@app.post("/v1/chat/completions")
async def proxy_chat_completion(request: Request):
    try:
        body = await request.json()
        
        # 1. Extract the actual user text from the OpenAI-formatted payload
        messages = body.get("messages", [])
        if not messages:
            raise HTTPException(status_code=400, detail="No messages provided.")
        user_prompt = messages[-1].get("content", "")
        
        # 2. Check the Semantic Cache
        cached_response = await check_cache(user_prompt)
        
        if cached_response:
            # Return a mock OpenAI JSON response so the calling app doesn't break
            return JSONResponse({
                "choices": [{"message": {"role": "assistant", "content": cached_response}}],
                "usage": {"total_tokens": 0, "echo_node_cache_hit": True}
            })

        # 3. Cache Miss - Forward to actual LLM
        headers = {
            "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
            "Content-Type": "application/json"
        }
        
        body["stream"] = False # Disabled temporarily to easily extract the full string
        
        response = await client.post(OPENAI_URL, json=body, headers=headers, timeout=60.0)
        response_data = response.json()
        
        # 4. Save the new answer to Redis
        llm_answer = response_data["choices"][0]["message"]["content"]
        await save_to_cache(user_prompt, llm_answer)
        
        return response_data

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
