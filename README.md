# HR Agent

HR Agent is a voice-enabled AI assistant built for human resources workflows. It lets HR teams interact via a live voice interface powered by LiveKit, OpenAI, and Deepgram, while managing employee data through a PostgreSQL database. A Streamlit UI provides pages for voice interaction, employee CRUD operations, offer letter generation, analytics, and text-based queries. An orchestration layer built on LangGraph routes requests to the appropriate pipeline nodes.

---

## Setup & Running the Project

### 1. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it:

- **Windows**
  ```bash
  venv\Scripts\activate
  ```
- **macOS / Linux**
  ```bash
  source venv/bin/activate
  ```

---

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

---

### 3. Set Up the Database

This project uses **PostgreSQL**. Make sure PostgreSQL is installed and running on your machine.

1. Create the database:

   ```sql
   CREATE DATABASE hr_agent;
   ```

2. Run Alembic migrations to create all the required tables:

   ```bash
   alembic upgrade head
   ```

---

### 4. Configure Environment Variables

Copy the sample environment file and fill in your values:

```bash
cp .env.sample .env
```

Open `.env` and provide the required credentials:

| Variable | Description |
|---|---|
| `LIVEKIT_URL` | Your LiveKit server URL |
| `LIVEKIT_API_KEY` | LiveKit API key |
| `LIVEKIT_API_SECRET` | LiveKit API secret |
| `OPENAI_API_KEY` | OpenAI API key |
| `DEEPGRAM_API_KEY` | Deepgram API key |
| `DB_NAME` | PostgreSQL database name (e.g. `hr_agent`) |
| `DB_USER` | PostgreSQL username |
| `DB_PASSWORD` | PostgreSQL password |
| `DB_HOST` | Database host (e.g. `localhost`) |
| `DB_PORT` | Database port (e.g. `5432`) |

---

### 5. Run the Project

Start the **voice agent backend**:

```bash
python agent.py dev
```

Start the **Streamlit UI** (in a separate terminal):

```bash
streamlit run main.py
```

Both processes must be running at the same time for the full application to work.
