import os
import logging
import time

import psycopg
from dotenv import load_dotenv
from openai import OpenAI
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

load_dotenv()

log = logging.getLogger("yumquest")

# -------------------------
# Configuration
# -------------------------

_openai_client = None
_bedrock_client = None
_embedder = None

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://yumquest:yumquest@localhost:5434/yumquest"
)

DEFAULT_PROVIDER = os.getenv("DEFAULT_PROVIDER", "openai").lower()

TOP_K = int(os.getenv("TOP_K", "5"))
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))
MAX_QUESTION_CHARS = 1000

MODELS = {
    "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    "bedrock": os.getenv(
        "BEDROCK_MODEL_ID",
        "us.amazon.nova-lite-v1:0"
    ),
}

PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "us.amazon.nova-lite-v1:0": (0.06, 0.24),
}

if DEFAULT_PROVIDER not in MODELS:
    raise ValueError(
        f"Unsupported provider: {DEFAULT_PROVIDER}"
    )

MODEL = MODELS[DEFAULT_PROVIDER]


# -------------------------
# Embedding Model
# -------------------------

def get_embedder():
    global _embedder

    if _embedder is None:
        try:
            _embedder = SentenceTransformer(
                "all-MiniLM-L12-v2"
            )
        except Exception as e:
            raise RuntimeError(
                "Could not load embedding model"
            ) from e

    return _embedder


# -------------------------
# Database
# -------------------------

def get_conn():
    conn = psycopg.connect(DB_URL)
    register_vector(conn)
    return conn


# -------------------------
# Recipe Retrieval
# -------------------------


def search(query, k=TOP_K):

    embedder = get_embedder()

    query_vec = embedder.encode(
        query,
        convert_to_numpy=True
    )

    vegetarian = any(
        word in query.lower()
        for word in ["vegetarian", "vegan", "plant-based"]
    )

    with get_conn() as conn:

        if vegetarian:

            return conn.execute(
                """
                SELECT id, title, tags, ingredients, direction
                FROM recipes
                WHERE
                    ingredients !~* 
                    '\\m(chicken|beef|pork|bacon|ham|sausage|chorizo|turkey|lamb|fish|salmon|tuna|shrimp|prawn|anchovy|meat)\M'
                AND
                    title !~*
                    '\\m(chicken|beef|pork|bacon|ham|sausage|chorizo|turkey|lamb|fish|salmon|tuna|shrimp|prawn|anchovy|meat)\M'
                ORDER BY embedding <=> %s
                LIMIT %s
                """,
                (query_vec, k),
            ).fetchall()

        return conn.execute(
            """
            SELECT id, title, tags, ingredients, direction
            FROM recipes
            ORDER BY embedding <=> %s
            LIMIT %s
            """,
            (query_vec, k),
        ).fetchall()



# -------------------------
# Prompt Construction
# -------------------------

def build_prompt(query, recipes):
    context = ""

    for recipe_id, title, tags, ingredients, direction in recipes:
        context += (
            f"RECIPE: {title}\n"
            f"Tags: {tags}\n"
            f"Ingredients: {ingredients}\n"
            f"Directions: {direction[:1500]}\n\n"
        )

    return (
    "You are YumQuest, a helpful recipe assistant.\n"
    "Answer using only the recipes in the provided context.\n"
    "Respect all dietary restrictions in the user's question.\n"
    "Never recommend a recipe containing meat when the user requests vegetarian food.\n"
    "Never assume a non-vegetarian recipe can be made vegetarian "
    "unless the context explicitly provides a suitable substitution.\n"
    "Do not invent ingredients or cooking instructions.\n"
    "Mention the title of each recipe you recommend.\n"
    "If no suitable recipes exist, say so.\n\n"
    f"CONTEXT:\n{context}\n"
    f"QUESTION: {query}"
)


# -------------------------
# Cost Estimation
# -------------------------

def estimate_cost(model, p_tok, c_tok):
    if model not in PRICES:
        return None

    price_in, price_out = PRICES[model]

    return (
        p_tok * price_in + c_tok * price_out
    ) / 1_000_000


# -------------------------
# OpenAI Client
# -------------------------

def get_openai_client():
    global _openai_client

    if _openai_client is None:
        key = os.getenv("OPENAI_API_KEY")

        if not key:
            raise RuntimeError(
                "OPENAI_API_KEY not found in environment"
            )

        _openai_client = OpenAI(
            api_key=key,
            timeout=LLM_TIMEOUT,
            max_retries=2
        )

    return _openai_client


def ask_openai(prompt):
    client = get_openai_client()

    start = time.perf_counter()

    response = client.chat.completions.create(
        model=MODELS["openai"],
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    seconds = time.perf_counter() - start

    answer = response.choices[0].message.content or ""

    p_tok = response.usage.prompt_tokens
    c_tok = response.usage.completion_tokens

    cost = estimate_cost(
        MODELS["openai"],
        p_tok,
        c_tok
    )

    return answer, p_tok, c_tok, cost, seconds


# -------------------------
# Amazon Bedrock Client
# -------------------------

def get_bedrock_client():
    global _bedrock_client

    if _bedrock_client is None:
        import boto3
        from botocore.config import Config

        _bedrock_client = boto3.client(
            "bedrock-runtime",
            region_name=os.getenv("AWS_REGION", "us-east-1"),
            config=Config(
                connect_timeout=10,
                read_timeout=LLM_TIMEOUT,
                retries={
                    "max_attempts": 3,
                    "mode": "standard"
                }
            )
        )

    return _bedrock_client


def ask_bedrock(prompt):
    client = get_bedrock_client()

    start = time.perf_counter()

    response = client.converse(
        modelId=MODELS["bedrock"],
        messages=[
            {
                "role": "user",
                "content": [
                    {"text": prompt}
                ]
            }
        ],
        inferenceConfig={
            "maxTokens": 1000,
            "temperature": 0.3
        }
    )

    seconds = time.perf_counter() - start

    answer = "".join(
        item.get("text", "")
        for item in response["output"]["message"]["content"]
    )

    usage = response["usage"]

    p_tok = usage["inputTokens"]
    c_tok = usage["outputTokens"]

    cost = estimate_cost(
        MODELS["bedrock"],
        p_tok,
        c_tok
    )

    return answer, p_tok, c_tok, cost, seconds


# -------------------------
# LLM Provider Selection
# -------------------------

def ask_llm(prompt):

    if DEFAULT_PROVIDER == "openai":
        return ask_openai(prompt)

    elif DEFAULT_PROVIDER == "bedrock":
        return ask_bedrock(prompt)

    raise ValueError(
        f"Unsupported provider: {DEFAULT_PROVIDER}"
    )


# -------------------------
# Conversation Storage
# -------------------------

def save_conversation(
    query,
    answer,
    recipe_ids,
    p_tok,
    c_tok,
    cost,
    seconds
):
    with get_conn() as conn:
        result = conn.execute(
            """
            INSERT INTO conversations (
                question,
                answer,
                model,
                recipe_ids,
                prompt_tokens,
                response_tokens,
                cost_usd,
                response_seconds
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                query,
                answer,
                MODEL,
                recipe_ids,
                p_tok,
                c_tok,
                cost,
                seconds
            ),
        )

        return result.fetchone()[0]


def save_feedback(conversation_id, value):
    if value not in (-1, 1):
        raise ValueError("Feedback must be -1 or 1")

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE conversations
            SET feedback = %s
            WHERE id = %s
            """,
            (value, conversation_id)
        )


def recent_conversations(limit=5):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT id, question, model, cost_usd,
                feedback, created_at
            FROM conversations
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit,),
        ).fetchall()


# -------------------------
# Main RAG Pipeline
# -------------------------

def answer_query(query):

    query = query.strip()

    if not query:
        raise ValueError("Question cannot be empty")

    if len(query) > MAX_QUESTION_CHARS:
        raise ValueError(
            f"Question cannot exceed {MAX_QUESTION_CHARS} characters"
        )

    recipes = search(query)

    prompt = build_prompt(query, recipes)

    answer, p_tok, c_tok, cost, total_time = ask_llm(prompt)

    conv_id = save_conversation(
        query,
        answer,
        [r[0] for r in recipes],
        p_tok,
        c_tok,
        cost,
        total_time
    )

    return {
        "id": conv_id,
        "answer": answer,
        "recipes": recipes,
        "model": MODEL,
        "prompt_tokens": p_tok,
        "response_tokens": c_tok,
        "cost": cost,
        "seconds": total_time
    }
