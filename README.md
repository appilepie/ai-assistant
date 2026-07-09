# Search-Backed AI Assistant

A FastAPI web assistant that answers normal questions with search-backed sources, handles exact calculations, saves lightweight memory, and presents everything in a clean chat UI.

## Features

- Automatic web answer mode for everyday questions
- Wikipedia and DuckDuckGo-backed source lookup
- Structured replies with short answer, details, and source links
- Exact calculator support for math expressions
- SQLite-backed chat history and memory
- Clear chat, new session, clickable sources, and copyable answers
- Compact dashboard with light and dark theme switch
- Optional OpenAI mode through environment variables

## Demo Questions

Try these after starting the app:

```text
what is calculator
how does photosynthesis work
who is Nikola Tesla
calculate 45 * 19
remember that I am building this for my resume
```

## Tech Stack

- Backend: FastAPI, Python, SQLite
- Frontend: HTML, CSS, vanilla JavaScript
- Search: Wikipedia summary API, DuckDuckGo instant/search results
- Optional LLM: OpenAI-compatible chat completions

## Run Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

## Optional LLM Mode

Copy the example environment file:

```bash
cp .env.example .env
```

Then set:

```bash
ENABLE_LLM=1
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4.1-mini
```

The app works without an API key by using search-backed deterministic answers.

## Project Structure

```text
.
├── main.py
├── requirements.txt
├── templates/
│   └── index.html
└── static/
    ├── app.js
    └── styles.css
```

## Notes

- Search quality depends on public source availability and internet access.
- `assistant.db` is generated locally and should not be committed.
- `.venv/`, `.env`, cache files, and zip files are ignored by Git.

## License

MIT
