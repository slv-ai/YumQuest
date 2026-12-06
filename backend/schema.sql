
-- Enable pgvector
CREATE EXTENSION IF NOT EXISTS vector;


-- =====================================
-- Recipe Catalog
-- =====================================

CREATE TABLE IF NOT EXISTS recipes (
    id SERIAL PRIMARY KEY,

    title TEXT NOT NULL UNIQUE,

    tags TEXT,

    ingredients TEXT,

    direction TEXT,

    embedding VECTOR(384),

    -- Automatically generated keyword search vector
    search_vector TSVECTOR GENERATED ALWAYS AS (

        setweight(
            to_tsvector(
                'english',
                coalesce(title, '')
            ),
            'A'
        )

        ||

        setweight(
            to_tsvector(
                'english',
                coalesce(ingredients, '')
            ),
            'A'
        )

        ||

        setweight(
            to_tsvector(
                'english',
                coalesce(tags, '')
            ),
            'B'
        )

        ||

        setweight(
            to_tsvector(
                'english',
                coalesce(direction, '')
            ),
            'C'
        )

    ) STORED
);


-- =====================================
-- Semantic Search Index
-- =====================================

CREATE INDEX IF NOT EXISTS recipes_embedding_idx
ON recipes
USING hnsw (embedding vector_cosine_ops);


-- =====================================
-- Keyword Search Index
-- =====================================

CREATE INDEX IF NOT EXISTS recipes_search_vector_idx
ON recipes
USING GIN (search_vector);


-- =====================================
-- Conversation History
-- =====================================

CREATE TABLE IF NOT EXISTS conversations (
    id SERIAL PRIMARY KEY,

    question TEXT NOT NULL,

    answer TEXT NOT NULL,

    model TEXT,

    recipe_ids INT[],

    prompt_tokens INT,

    response_tokens INT,

    cost_usd NUMERIC(10,6),

    response_seconds REAL,

    feedback INT CHECK (feedback IN (-1, 1) OR feedback IS NULL),

    created_at TIMESTAMPTZ DEFAULT now()
);
