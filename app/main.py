from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
import httpx
import os
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="EchoNode API Gateway")

# We use httpx.AsyncClient to handle concurrent requests without blocking
client = httpx.AsyncClient()

OPENAI_URL = "https://api.openai.com/v1/chat/completions"

@app.post("/v1/chat/completions")
async def proxy_chat_completion(request: Request):
    try:
        # 1. Parse the incoming request from your local apps
        body = await request.json()
        
        # TODO: Implement Redis Semantic Cache Check Here!
        # If match found -> return cached string instantly.

        # 2. Prepare headers with YOUR master API key
        headers = {
            "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
            "Content-Type": "application/json"
        }

        # 3. Forward the request to the real LLM provider asynchronously
        # We use stream=True to handle streaming text responses
        req = client.build_request("POST", OPENAI_URL, json=body, headers=headers)
        response = await client.send(req, stream=True)

        # 4. Stream the chunks back to the original caller
        return StreamingResponse(
            response.aiter_bytes(), 
            status_code=response.status_code,
            media_type=response.headers.get("content-type")
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.on_event("shutdown")
async def shutdown_event():
    await client.aclose()
