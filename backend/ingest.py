
import os
import pandas as pd
import psycopg

from pathlib import Path
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer


# =====================================
# Configuration
# =====================================

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

load_dotenv(PROJECT_DIR / ".env")

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://yumquest:yumquest@localhost:5434/yumquest"
)

DATA_FILE = PROJECT_DIR / "data" / "cleandata_recipes.json"

MODEL_NAME = "all-MiniLM-L12-v2"


# =====================================
# Load recipe dataset
# =====================================

df = pd.read_json(DATA_FILE)

recipes = df.to_dict(orient="records")

if not recipes:
    raise ValueError("No recipes found in dataset")

print(f"Total recipes loaded: {len(recipes)}")
print(f"Columns: {list(df.columns)}")


# =====================================
# Load embedding model
# =====================================

print("\nLoading embedding model...")

model = SentenceTransformer(MODEL_NAME)

print("Embedding model loaded successfully!")


# =====================================
# Ingestion
# =====================================

inserted = 0
skipped = 0

with psycopg.connect(DB_URL) as conn:

    register_vector(conn)

    for i, recipe in enumerate(recipes, start=1):

        try:

            title = str(recipe.get("title") or "").strip()
            tags = str(recipe.get("tags") or "").strip()
            ingredients = str(
                recipe.get("ingredients") or ""
            ).strip()
            direction = str(
                recipe.get("direction") or ""
            ).strip()

            if not title:
                print(f"Skipping recipe {i}: missing title")
                skipped += 1
                continue

            # Text used to generate semantic embeddings
            text = "\n".join([
                title,
                tags,
                ingredients,
                direction
            ])

            embedding = model.encode(
                text,
                convert_to_numpy=True,
                normalize_embeddings=True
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
                    embedding
                )
            )

            if result.fetchone():
                inserted += 1
            else:
                skipped += 1

            if i % 50 == 0:
                print(
                    f"Processed {i}/{len(recipes)} "
                    f"| Inserted: {inserted} "
                    f"| Skipped: {skipped}"
                )

        except Exception as error:
            print(f"Error processing recipe {i}: {error}")
            raise


# =====================================
# Final report
# =====================================

with psycopg.connect(DB_URL) as conn:

    total = conn.execute(
        "SELECT COUNT(*) FROM recipes"
    ).fetchone()[0]

print("\n========== INGESTION COMPLETE ==========")
print(f"Dataset recipes : {len(recipes)}")
print(f"Inserted        : {inserted}")
print(f"Skipped         : {skipped}")
print(f"Database total  : {total}")
