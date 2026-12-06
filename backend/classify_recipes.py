
import os
import re
import psycopg

from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent

load_dotenv(PROJECT_DIR / ".env")

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://yumquest:yumquest@localhost:5434/yumquest"
)


# =====================================
# Ingredient patterns
# =====================================

ANIMAL_PATTERNS = [
    r"\bchicken\b",
    r"\bbeef\b",
    r"\bpork\b",
    r"\bbacon\b",
    r"\bham\b",
    r"\bsausage\b",
    r"\bchorizo\b",
    r"\bturkey\b",
    r"\blamb\b",
    r"\bfish\b",
    r"\bsalmon\b",
    r"\btuna\b",
    r"\bshrimp\b",
    r"\bprawn\b",
    r"\bcrab\b",
    r"\blobster\b",
    r"\banchov(?:y|ies)\b",
    r"\bgelatin\b",
    r"\bchipolata\b",
]

ANIMAL_STOCK_PATTERNS = [
    r"\bchicken stock\b",
    r"\bbeef stock\b",
    r"\bfish stock\b",
    r"\banimal stock\b",
    r"\bbone broth\b",
    r"\bmeat stock\b",
]

AMBIGUOUS_PATTERNS = [
    r"\bdashi\b",
    r"\bworcestershire sauce\b",
    r"\brennet\b",
    r"\bgelatine\b",
]

PLANT_PROTEIN_PATTERNS = [
    r"\bchickpeas?\b",
    r"\blentils?\b",
    r"\bbeans?\b",
    r"\bpeas?\b",
    r"\btofu\b",
    r"\btempeh\b",
    r"\bsoy\b",
    r"\bquinoa\b",
    r"\bnuts?\b",
    r"\bpeanuts?\b",
]


# =====================================
# Matching utility
# =====================================

def matches(text, patterns):

    return any(
        re.search(pattern, text, re.IGNORECASE)
        for pattern in patterns
    )


# =====================================
# Classification
# =====================================

def classify_recipe(ingredients):

    text = ingredients.lower()

    animal = matches(text, ANIMAL_PATTERNS)

    animal_stock = matches(
        text,
        ANIMAL_STOCK_PATTERNS
    )

    ambiguous = matches(
        text,
        AMBIGUOUS_PATTERNS
    )

    plant_protein = matches(
        text,
        PLANT_PROTEIN_PATTERNS
    )

    if animal or animal_stock:

        dietary = "non_vegetarian"

    elif ambiguous:

        dietary = "unknown"

    else:

        dietary = "vegetarian"

    if animal and plant_protein:
        protein = "mixed"

    elif animal:
        protein = "animal"

    elif plant_protein:
        protein = "plant"

    else:
        protein = "unknown"

    return dietary, protein


# =====================================
# Database update
# =====================================

def main():

    with psycopg.connect(DB_URL) as conn:

        recipes = conn.execute(
            """
            SELECT id, title, ingredients
            FROM recipes
            """
        ).fetchall()

        for recipe_id, title, ingredients in recipes:

            dietary, protein = classify_recipe(
                ingredients or ""
            )

            conn.execute(
                """
                UPDATE recipes
                SET dietary_type = %s,
                    protein_type = %s
                WHERE id = %s
                """,
                (
                    dietary,
                    protein,
                    recipe_id
                )
            )

        print(f"Processed {len(recipes)} recipes")


if __name__ == "__main__":
    main()
