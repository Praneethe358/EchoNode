import os
import numpy as np
from redis import asyncio as aioredis
from redis.commands.search.field import TextField, VectorField
from redis.commands.search.indexDefinition import IndexDefinition, IndexType
from redis.commands.search.query import Query
from sentence_transformers import SentenceTransformer

# Load the lightweight embedding model into memory
print("Loading embedding model...")
encoder = SentenceTransformer('all-MiniLM-L6-v2')
DIMENSIONS = 384  

INDEX_NAME = "prompt_cache"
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

async def check_cache(prompt: str, threshold: float = 0.05): 
    """
    Checks if a semantically similar prompt exists.
    Threshold: Cosine distance (0.0 is an exact match). 0.05 allows for slight variations.
    """
    # 1. Instantly embed the prompt locally
    vector = encoder.encode(prompt).astype(np.float32).tobytes()

    # 2. Query Redis for the single nearest neighbor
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
            print(f"⚡ CACHE HIT! Distance: {score}")
            return doc.response.decode('utf-8') if isinstance(doc.response, bytes) else doc.response
            
    print("⏳ CACHE MISS. Forwarding to LLM...")
    return None

async def save_to_cache(prompt: str, response: str):
    vector = encoder.encode(prompt).astype(np.float32).tobytes()
    cache_id = f"cache:{abs(hash(prompt))}" 
    
    await redis_client.hset(cache_id, mapping={
        "prompt": prompt,
        "response": response,
        "embedding": vector
    })
