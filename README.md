# RideWise Assist

Chat assistant for RideWise customers and support agents, over `ridewise.db` and the five policy documents.

## Setup (Python 3.10+)
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```
1. Copy the provided `ridewise.db` to `data/ridewise.db`.
2. In `.env`, set `LLM_API_KEY` and `LLM_MODEL` (and `LLM_BASE_URL` if the organisers give one). Never commit `.env`.
3. Run `streamlit run app.py`, then choose a role in the sidebar.

Tests (no LLM needed): `python -m unittest tests.test_core`

## Architecture
```mermaid
flowchart LR
    U[Streamlit chat] --> A[agent.py: LLM tool loop]
    A --> T[tools.py: role-bound Session]
    T --> C[calculators.py: money rules]
    T --> D[(db.py: read-only SQLite)]
    P[policies/*.md] --> R[retriever.py: chunks + embeddings]
    R --> T
    K[config.py: rates, slabs, cutoff] --> C
```

## Policy search
`POLICY_MODE=rag` (default) chunks and embeds the policies. Set `EMBED_MODEL` to use a provided embedding model; otherwise a local model is downloaded on first use. `POLICY_MODE=full` skips retrieval.

## "Now"
The database is a snapshot, so `AS_OF` defaults to 10 Oct 2026 09:00 IST. Set `AS_OF=now` to use the real clock.

## Changing the business rules
Edit the slabs, fees or cutoff in `config.py` and the matching text in `policies/`. The policy files are transcribed from the PDFs, including the tables that exist only as images.
