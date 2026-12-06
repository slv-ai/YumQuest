
import os
import pandas as pd
import psycopg

from pathlib import Path
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

# -------------------------
# Paths and configuration
# -------------------------

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

load_dotenv(BASE_DIR.parent / ".env")

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://yumquest:yumquest@localhost:5434/yumquest"
)

DATA_FILE = PROJECT_DIR / "data" / "cleandata_recipes.json"

# -------------------------
# Load recipes
# -------------------------

df = pd.read_json(DATA_FILE)
recipes = df.to_dict(orient="records")

if not recipes:
    raise ValueError("No recipes found in JSON file")

print(f"{len(recipes)} recipes loaded")
print(f"Columns: {list(recipes[0].keys())}")

# -------------------------
# Load embedding model
# -------------------------

model = SentenceTransformer("all-MiniLM-L12-v2")

inserted_recipes = 0

# -------------------------
# Database insertion
# -------------------------

with psycopg.connect(DB_URL) as conn:

    conn.execute((BASE_DIR / "schema.sql").read_text())
    register_vector(conn)

    for i, recipe in enumerate(recipes, start=1):

        try:
            title = recipe.get("title", "") or ""
            tags = recipe.get("tags", "") or ""
            ingredients = recipe.get("ingredients", "") or ""
            direction = recipe.get("direction", "") or ""

            if not title.strip():
                print(f"Skipping recipe {i}: missing title")
                continue

            # Prepare embedding text
            text = "\n".join(
                str(part).strip()
                for part in [title, tags, ingredients, direction]
                if part and str(part).strip()
            )

            embedding = model.encode(
                text,
                convert_to_numpy=True
            )

            result = conn.execute(
                """
                INSERT INTO recipes
                    (title, tags, ingredients, direction, embedding)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (title) DO NOTHING
                RETURNING id
                """,
                (
                    title,
                    tags,
                    ingredients,
                    direction,
                    embedding,
                ),
            )

            if result.fetchone() is not None:
                inserted_recipes += 1

            if i % 50 == 0:
                print(f"Processed {i}/{len(recipes)} recipes")

        except Exception as error:
            print(f"Error processing recipe {i}: {error}")
            raise

print(f"\nTotal recipes in dataset: {len(recipes)}")
print(f"New recipes inserted: {inserted_recipes}")


### RUN THIS COMMAND to connect database :psql "postgresql://yumquest:yumquest@localhost:5434/yumquest"
### for ingestion: python3 ingest.py