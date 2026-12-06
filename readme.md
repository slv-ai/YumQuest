# YumQuest

A recipe question-answering assistant built with **Retrieval-Augmented Generation (RAG)**.
Ask a cooking question in plain language; YumQuest finds the most relevant recipes in a
**Postgres + pgvector** database and asks an LLM to answer **using only those recipes**.
Switch between **OpenAI** and **Amazon Bedrock** with a single flag, and compare them on
cost, speed, and answer quality.

It comes with a **React web interface** and a **FastAPI backend**, plus a command-line interface for quick testing.

## Main Application – Recipe Question Answering
![YumQuest React Application](screenshots/img1.png)


### Recent Conversation History
![YumQuest Answers and History](screenshots/img2.png)

## How it works

```mermaid
flowchart LR
    Q["Question"] --> E["Embed with MiniLM<br/>(384 numbers)"]
    E --> S[("Postgres + pgvector<br/>top 5 closest recipes")]
    S --> P["Build prompt:<br/>question + 5 recipes"]
    P --> L{"Provider"}
    L -->|openai| O["OpenAI<br/>gpt-4o-mini"]
    L -->|bedrock| B["Amazon Bedrock<br/>Nova Lite"]
    O --> A["Answer"]
    B --> A
    A --> D[("conversations table<br/>tokens, cost, latency, feedback")]
```

The web app wraps that pipeline like this:

```mermaid
flowchart LR
    U["Browser<br/>React + Vite"] -->|"/api/ask<br/>/api/feedback<br/>/api/history"| F["FastAPI<br/>api.py"]
    F --> R["rag.py<br/>search, prompt, LLM, save"]
    R --> DB[("Postgres + pgvector")]
    R --> LLM["OpenAI / Bedrock"]
```

1. The question is turned into an **embedding** (a list of 384 numbers) with `all-MiniLM-L12-v2`.
2. Postgres finds the 5 recipes whose embeddings are closest (`ORDER BY embedding <=> query`).
3. Those recipes and the question are put into one prompt that tells the LLM to answer only from them.
4. The answer is shown with the recipes it was based on, and saved with its metadata
   (model, tokens, cost, response time, which recipes were used, and optional 👍/👎 feedback).


## Features

- **React frontend:** Interactive recipe question-answering interface with
  formatted answers, recipe sources, cost information, and conversation history.
- **FastAPI backend:** REST API for questions, feedback, health checks,
  and conversation history.
- **Hybrid retrieval:** Combines semantic vector search and PostgreSQL
  full-text keyword search using Reciprocal Rank Fusion (RRF).
- **Dietary filtering:** Supports vegetarian and non-vegetarian recipe
  filtering using database classifications.
- **Recipe classification:** Recipes are classified by dietary type,
  protein type, and protein-rich status.
- **Multiple LLM providers:** Supports OpenAI and Amazon Bedrock.
- **Cost and latency tracking:** Tracks prompt tokens, completion tokens,
  estimated API cost, and response time.
- **Conversation history:** Saves questions, answers, recipe sources,
  and user feedback in PostgreSQL.
- **User feedback:** Supports thumbs-up and thumbs-down ratings.
- **Evaluation:** Includes retrieval evaluation using hit@5 and MRR.

## Tech stack

Python · FastAPI · React (Vite) · PostgreSQL 16 · pgvector · sentence-transformers (MiniLM) · OpenAI API · Amazon Bedrock (Converse API) · Docker Compose

## Quick start (local)

**Prerequisites:** Python 3.10+, Node.js 20.19+ (or 22.12+), Docker, an OpenAI API key (and optionally an AWS account for Bedrock).

```bash
# 1. Start Postgres with pgvector
docker compose up -d

# 2. Install dependencies
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Configure
cp .env.example .env               # then put your OPENAI_API_KEY in .env

# 4. Load the recipes (creates the tables, embeds 360 recipes, inserts them)
python ingest.py

# 5. Ask a question
python ask.py "high protein vegetarian dinner with chickpeas"
```

The first run downloads the embedding model

### Run the web app

Use two terminals.

```bash
# Terminal 1: the backend (from the project root, with the virtual environment active)
uvicorn api:app --port 8000
# Interactive API docs: http://127.0.0.1:8000/docs

# Terminal 2: the frontend
cd frontend
npm install
npm run dev
# Open the address it prints (usually http://localhost:5173)
```

During development the frontend sends every `/api/...` request to the backend through Vite's proxy (see `frontend/vite.config.js`), so no CORS setup is needed.

## API

| Method and path | What it does |
|---|---|
| `GET /api/health` | Checks that the backend can reach the database |
| `POST /api/ask` | Body `{"question": "..."}` (optional `"provider"`). Returns the answer, closest recipes, model, tokens, cost, and time, and saves the conversation |
| `POST /api/feedback` | Body `{"conversation_id": 1, "value": 1}` where value is `1` (👍) or `-1` (👎) |
| `GET /api/history?limit=10` | Recent conversations, newest first |

Invalid requests get a `422` automatically (empty or over-long question, unknown provider, bad feedback value).

### Useful commands

```bash
python ask.py "quick pasta dinner" --provider bedrock    # use Bedrock instead of OpenAI
python ask.py "quick pasta dinner" --no-save             # don't write to the database
python ask.py "quick pasta dinner" --debug               # show the technical cause if something fails
python eval.py                                           # evaluate retrieval (free)
python eval.py --llm --provider openai                   # also evaluate full answers
python eval.py --llm --provider bedrock
```

To look at what was saved:

```sql
SELECT question, model, prompt_tokens, completion_tokens, cost_usd, response_seconds, feedback
FROM conversations ORDER BY id DESC LIMIT 10;
```

## Configuration

All settings live in `.env` (copy `.env.example`). Every one except the keys is optional.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | local Docker Postgres | Where recipes and conversations live |
| `DEFAULT_PROVIDER` | `openai` | Provider used when `--provider` is not given |
| `OPENAI_API_KEY` | – | Needed only for the OpenAI provider |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model |
| `AWS_REGION` | `us-east-1` | Region for Bedrock |
| `BEDROCK_MODEL_ID` | `us.amazon.nova-lite-v1:0` | Bedrock model (must be enabled in your account) |
| `TOP_K` | `5` | How many recipes are sent to the LLM |
| `LLM_TIMEOUT` | `30` | Seconds to wait for the LLM |
| `MAX_DISTANCE` | unset | If set, recipes farther than this count as "not relevant" |

> Prices used for cost tracking are in the `PRICES` table in `rag.py`. If you change a model, update its price there.

## Using Amazon Bedrock

1. Run `aws configure` with an IAM user that is allowed `bedrock:InvokeModel`. Credentials stay in `~/.aws/`, never in `.env`.
2. In the Bedrock console, make sure your chosen model is enabled in your region.
3. Run `python ask.py "your question" --provider bedrock`.

## Using Amazon RDS for PostgreSQL

The app is configured entirely through `DATABASE_URL`, so using RDS needs **no code changes**:

1. Create an RDS for PostgreSQL instance. Allow inbound port 5432 only from your own IP in its security group.
2. Put the connection string in `.env` (SSL is usually required on RDS):
   ```
   DATABASE_URL=postgresql://USER:PASSWORD@YOUR-ENDPOINT:5432/DBNAME?sslmode=require
   ```
3. Run `python ingest.py` once to create the extension and tables and load the recipes.
4. Use the app exactly as before.

## Data model

```
recipes        id, title, tags, ingredients, direction, embedding vector(384)
conversations  id, question, answer, model, recipe_ids[], prompt_tokens, completion_tokens,
               cost_usd, response_seconds, feedback (+1 / -1 / NULL), created_at
```

## Project structure

```
.
├── data/cleandata_recipes.json   # 360 recipes
├── docker-compose.yml            # Postgres + pgvector
├── schema.sql                    # tables: recipes, conversations
├── ingest.py                     # load recipes: read, embed, insert
├── rag.py                        # search -> prompt -> LLM -> save, plus error handling
├── api.py                        # FastAPI backend (thin layer over rag.py)
├── ask.py                        # command-line interface
├── eval.py                       # evaluation
├── eval_questions.json           # evaluation questions
├── frontend/                     # React web interface (Vite)
│   ├── vite.config.js            # dev proxy: /api -> FastAPI
│   └── src/
│       ├── App.jsx               # page layout and state
│       ├── api.js                # all calls to the backend
│       └── components/
│           ├── Answer.jsx        # one answer, sources, cost, 👍/👎
│           └── History.jsx       # recent questions
├── requirements.txt
└── .env.example
```

## Design decisions

- **pgvector inside Postgres instead of a separate vector database.** With a few hundred recipes one database is simpler to run and to move to a managed service, and the search is an ordinary SQL query.
- **One function per provider with the same return shape.** Adding a model means adding one function, and the rest of the code does not change.
- **Unknown price means unknown cost.** An earlier version of this project used the wrong price constants and overstated cost; now a model without a known price reports `None`.
- **Answers are never lost to a storage problem.** Saving happens after the LLM call and its failure only produces a warning.
- **Evaluation is part of the repo.** Changes such as a different embedding text or a distance cutoff can be checked with one command.



## Evaluation

`python eval.py` runs 22 questions from `eval_questions.json`: 18 on-topic and 4 off-topic ("Who won the World Cup in 2018?").
Edit the file to add your own.

**Retrieval (free).** A retrieved recipe counts as *relevant* if its title or ingredients contain at least one of the question's keywords.
- **hit@5:** is at least one relevant recipe in the top 5?
- **MRR:** how high does the first relevant recipe rank? (1.0 = always first)
- **Distance cutoff:** compares distances for on-topic and off-topic questions and suggests a `MAX_DISTANCE`, or reports honestly when the two overlap.

**Answers (`--llm`, a few cents).** Whether the answer names a retrieved recipe, whether off-topic questions are declined, average response time, and total cost.

Every run is appended to `eval_results.csv`, so changes can be compared over time.

### Results

| Run | hit@5 | MRR |
|---|---|---|
| Local Postgres, MiniLM, top 5 | _TODO_ | _TODO_ |

| Provider | Model | Avg time | Cost for 22 answers | Names a source (on-topic) | Declines off-topic |
|---|---|---|---|---|---|
| OpenAI | gpt-4o-mini | _TODO_ | _TODO_ | _TODO_ | _TODO_ |
| Bedrock | Nova Lite | _TODO_ | _TODO_ | _TODO_ | _TODO_ |

**Limitations of this evaluation:** keyword relevance is a rough proxy for "a good recipe", and a model can mention a recipe title while saying it doesn't fit.
The numbers are best used to compare before and after a change, not as absolute quality scores.

## Error handling

Failures that can reasonably happen are turned into a plain-English message, a clean exit, and no stack trace.
Add `--debug` to see the technical cause.

| Situation | Behavior |
|---|---|
| Database down, wrong password, unreachable host, missing extension or table, empty table | A specific message for the real cause. Connections time out after 5 seconds instead of hanging. |
| Nothing relevant found | The LLM is not called. The question is still saved, with no cost. |
| OpenAI: bad key, quota or rate limit, timeout, no network, server error, empty reply | A specific message for each. The OpenAI library retries transient errors automatically. |
| Bedrock: no credentials, access denied, wrong model id, throttling | A specific message with a hint on how to fix it. |
| Saving to the database fails | You still get your answer, plus a warning that it was not saved. |
| Over the API | A bad request is a `422`; a database or LLM problem is a `503` with a readable message; an unexpected bug is a `500` that does not leak internal details. The web app shows these messages, including a clear notice when the backend is not running. |

## Limitations and Future Improvements

- Dietary classification depends on the accuracy of the recipe dataset.
  Unknown or incorrectly classified recipes may affect filtering.
- Vegan filtering is not supported yet and is explicitly rejected.
- Ingredient-level allergy filtering is not fully implemented.
- Protein-rich classification needs further validation.
- The application does not currently support user authentication.
- API rate limiting is not implemented.
- Answers are generated all at once rather than streamed.
- Recipe retrieval quality depends on embedding quality and dataset coverage.

### Future Improvements

- Improve dietary and protein classification accuracy.
- Add verified vegan and allergy filtering.
- Implement user authentication and rate limiting.
- Add streaming LLM responses.
- Improve retrieval evaluation and ranking.
- Deploy the application using a cloud-hosted PostgreSQL database.

