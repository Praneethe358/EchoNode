import os
import json
import asyncio
import numpy as np
from redis import asyncio as aioredis
from redis.commands.search.field import TextField, VectorField
from redis.commands.search.index_definition import IndexDefinition, IndexType
from redis.commands.search.query import Query
from sentence_transformers import SentenceTransformer

print("Loading embedding model...")
encoder = SentenceTransformer('all-MiniLM-L6-v2')
DIMENSIONS = 384  

INDEX_NAME = "prompt_cache"
STATS_KEY = "echonode:stats"

redis_client = aioredis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"), decode_responses=False)

async def init_redis_index():
    try:
        await redis_client.ft(INDEX_NAME).info()
        print("Redis index ready.")
    except Exception:
        print("Creating Redis vector index...")
        schema = (
            TextField("prompt"),
            TextField("response"),
            VectorField(
                "embedding",
                "FLAT",
                {"TYPE": "FLOAT32", "DIM": DIMENSIONS, "DISTANCE_METRIC": "COSINE"}
            )
        )
        definition = IndexDefinition(prefix=["cache:"], index_type=IndexType.HASH)
        await redis_client.ft(INDEX_NAME).create_index(fields=schema, definition=definition)

async def increment_stat(field: str, amount: int = 1):
    await redis_client.hincrby(STATS_KEY, field, amount)

async def get_stats():
    raw_stats = await redis_client.hgetall(STATS_KEY)
    stats = {k.decode('utf-8'): int(v) for k, v in raw_stats.items()}
    hits = stats.get("cache_hits", 0)
    misses = stats.get("cache_misses", 0)
    total = hits + misses
    hit_rate = (hits / total * 100) if total > 0 else 0.0
    
    return {
        "total_requests": total,
        "cache_hits": hits,
        "cache_misses": misses,
        "cache_hit_rate": f"{hit_rate:.2f}%",
        "estimated_cost_saved_usd": f"${hits * 0.002:.4f}" # Approx savings for gpt-4o-mini scale
    }

async def check_cache(prompt: str, threshold: float = 0.05):
    vector = encoder.encode(prompt).astype(np.float32).tobytes()

    query = (
        Query("*=>[KNN 1 @embedding $vec AS vector_score]")
        .sort_by("vector_score")
        .return_fields("prompt", "response", "vector_score")
        .paging(0, 1)
        .dialect(2)
    )
    
    results = await redis_client.ft(INDEX_NAME).search(query, {"vec": vector})
    
    if results.docs:
        doc = results.docs[0]
        score = float(doc.vector_score)
        if score < threshold:
            print(f"⚡ CACHE HIT! Cosine distance: {score}")
            await increment_stat("cache_hits")
            return doc.response.decode('utf-8') if isinstance(doc.response, bytes) else doc.response
            
    print("⏳ CACHE MISS. Forwarding to LLM provider...")
    await increment_stat("cache_misses")
    return None

async def save_to_cache(prompt: str, response: str):
    if not response.strip():
        return
    vector = encoder.encode(prompt).astype(np.float32).tobytes()
    cache_id = f"cache:{abs(hash(prompt))}" 
    
    await redis_client.hset(cache_id, mapping={
        "prompt": prompt,
        "response": response,
        "embedding": vector
    })

async def simulate_cached_stream(cached_text: str):
    """
    Simulates SSE streaming for a cache hit so client applications receiving 
    stream=True don't break.
    """
    words = cached_text.split(" ")
    for i, word in enumerate(words):
        space = " " if i < len(words) - 1 else ""
        chunk = {
            "choices": [{"delta": {"content": word + space}}],
            "echo_node_cache_hit": True
        }
        yield f"data: {json.dumps(chunk)}\n\n"
        await asyncio.sleep(0.01) # Simulated high-speed stream delay
    yield "data: [DONE]\n\n"
