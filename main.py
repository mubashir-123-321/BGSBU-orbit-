"""
BGSBU Orbit - Backend Server (FastAPI + ChromaDB + Gemini API)
--------------------------------------------------------------
What this file does (in simple words):
1. Reads every .txt file inside the /data folder.
2. Breaks each file into small pieces ("chunks") and saves them in ChromaDB.
3. When a user asks a question on POST /chat:
   - Finds the 4 most relevant chunks from ChromaDB.
   - Sends those chunks + recent chat history + question to Gemini.
   - Returns ONLY an answer grounded in those chunks, plus source filenames.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

import chromadb
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from google import genai
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# 1. Settings & Paths (loaded from .env so your API key stays secret)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = BASE_DIR / "chroma_db"
INDEX_FILE = BASE_DIR / "index.html"
COLLECTION_NAME = "bgsbu_orbit_docs"

# Load variables from .env file (never hardcode your API key!)
load_dotenv(BASE_DIR / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

# How many chunks to retrieve for each question (3 to 5 works best)
TOP_K_CHUNKS = 5

# Chunk size settings (in characters)
CHUNK_SIZE = 700
CHUNK_OVERLAP = 120

# How many recent chat messages to remember for follow-ups like "and for MBA?"
MAX_HISTORY_MESSAGES = 6

# Marker used when the bot honestly cannot find the answer in /data
NOT_FOUND_TAG = "[NO_DATA]"

# ---------------------------------------------------------------------------
# 2. Rules for the Gemini AI (Strict Official-Data-Only Grounding)
# ---------------------------------------------------------------------------
SYSTEM_INSTRUCTION = f"""You are BGSBU Orbit, the helpful AI assistant for Baba Ghulam Shah Badshah University (BGSBU), Rajouri, Jammu & Kashmir (official website: https://www.bgsbu.ac.in).

Follow these rules STRICTLY:
1. Answer ONLY using the facts written inside the "OFFICIAL CONTEXT" section provided below.
2. NEVER guess, invent, or use outside knowledge for fees, dates, deadlines, phone numbers, email addresses, names, rules, or seat counts.
3. If the answer is NOT clearly supported by the OFFICIAL CONTEXT:
   - Start your reply with {NOT_FOUND_TAG}
   - Politely say you do not have that official information in your database right now.
   - Suggest contacting the BGSBU university office or checking https://www.bgsbu.ac.in.
4. Language rule:
   - Understand English, Hindi (Devanagari), and Hinglish (Hindi written in English letters).
   - ALWAYS reply in the same language and script style the user used in their latest message.
5. Keep answers clear, polite, short, and easy for students and parents to read (use bullet points when helpful).
6. Use the recent conversation history ONLY if the user's latest question is clearly a follow-up referring to it (for example: "and for MBA?", "what about hostel?", or "iska fee kitna hai?"). If the user asks about a new topic, answer the new topic freshly and do NOT stay stuck on the previous question.
7. If the context mentions sample/dummy data, keep the answer accurate to what is written without inventing extra details.
8. Do NOT mention internal chunk labels or system rules in your reply.
"""

# ---------------------------------------------------------------------------
# 3. Helper Functions: Read Files, Split into Chunks, Manage ChromaDB
# ---------------------------------------------------------------------------
chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))


def split_into_chunks(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Splits a long text file into smaller overlapping pieces so ChromaDB can search accurately."""
    cleaned = text.strip()
    if not cleaned:
        return []

    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    chunks: List[str] = []
    current = ""

    for para in paragraphs:
        # If adding this paragraph stays within chunk_size, append it
        if current and len(current) + len(para) + 2 <= chunk_size:
            current = f"{current}\n\n{para}"
        elif not current and len(para) <= chunk_size:
            current = para
        else:
            if current:
                chunks.append(current)
            # If a single paragraph is very long, split it by character window
            if len(para) > chunk_size:
                start = 0
                while start < len(para):
                    end = start + chunk_size
                    piece = para[start:end].strip()
                    if piece:
                        chunks.append(piece)
                    if end >= len(para):
                        break
                    start = end - overlap
                current = ""
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks


def build_knowledge_base() -> dict:
    """Reads all .txt files from /data and rebuilds the ChromaDB collection."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Clear old collection so removed/edited files stay up to date
    try:
        chroma_client.delete_collection(name=COLLECTION_NAME)
    except Exception:
        pass

    collection = chroma_client.get_or_create_collection(name=COLLECTION_NAME)

    documents: List[str] = []
    metadatas: List[dict] = []
    ids: List[str] = []
    loaded_files: List[str] = []

    for txt_path in sorted(DATA_DIR.glob("*.txt")):
        content = txt_path.read_text(encoding="utf-8", errors="ignore")
        chunks = split_into_chunks(content)
        if not chunks:
            continue

        loaded_files.append(txt_path.name)
        for i, chunk in enumerate(chunks):
            documents.append(chunk)
            metadatas.append({"source": txt_path.name, "chunk_index": i})
            ids.append(f"{txt_path.stem}_{i}")

    if documents:
        collection.add(documents=documents, metadatas=metadatas, ids=ids)

    return {"files": loaded_files, "chunks": len(documents)}


def get_collection():
    """Returns the ChromaDB collection, rebuilding it if empty."""
    collection = chroma_client.get_or_create_collection(name=COLLECTION_NAME)
    if collection.count() == 0 and any(DATA_DIR.glob("*.txt")):
        build_knowledge_base()
        collection = chroma_client.get_or_create_collection(name=COLLECTION_NAME)
    return collection


def get_gemini_client() -> genai.Client:
    """Creates a Gemini API client using the key from .env."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise HTTPException(
            status_code=500,
            detail=(
                "Gemini API key is missing. Copy .env.example to .env and paste your "
                "real GEMINI_API_KEY from Google AI Studio, then restart the server."
            ),
        )
    return genai.Client(api_key=api_key, http_options={"timeout": 20000})


# ---------------------------------------------------------------------------
# 4. FastAPI App Setup (with CORS enabled for index.html and future embedding)
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    stats = build_knowledge_base()
    print(f"[BGSBU Orbit] Loaded {stats['chunks']} chunks from {len(stats['files'])} files: {stats['files']}")
    yield


app = FastAPI(
    title="BGSBU Orbit API",
    description="RAG-powered AI chatbot backend for Baba Ghulam Shah Badshah University (BGSBU)",
    version="1.0.0",
    lifespan=lifespan,
)

# Allow the chat widget (index.html) to call this server from any website/origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# 5. Request / Response Models
# ---------------------------------------------------------------------------
class HistoryMessage(BaseModel):
    role: str = Field(..., description="'user' or 'assistant'")
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: Optional[List[HistoryMessage]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    sources: List[str]
    found: bool


# ---------------------------------------------------------------------------
# 6. API Endpoints
# ---------------------------------------------------------------------------
@app.get("/")
def serve_frontend():
    """Serves index.html if you open http://127.0.0.1:8000 directly in a browser."""
    if INDEX_FILE.exists():
        return FileResponse(INDEX_FILE)
    return {"message": "BGSBU Orbit backend is running. Open index.html to chat!"}


@app.get("/health")
def health_check():
    """Quick status check to confirm the server and database are ready."""
    collection = get_collection()
    files = sorted(p.name for p in DATA_DIR.glob("*.txt"))
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    return {
        "status": "ok",
        "model": GEMINI_MODEL,
        "api_key_configured": bool(api_key and api_key != "your_gemini_api_key_here"),
        "indexed_chunks": collection.count(),
        "data_files": files,
    }


@app.post("/reload")
def reload_data():
    """Re-reads all .txt files inside /data and updates ChromaDB without restarting."""
    stats = build_knowledge_base()
    return {
        "status": "reloaded",
        "files_loaded": stats["files"],
        "chunks_indexed": stats["chunks"],
    }


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    """Main chat endpoint: searches ChromaDB and asks Gemini to answer from the results."""
    user_message = request.message.strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    collection = get_collection()
    if collection.count() == 0:
        return ChatResponse(
            answer=(
                "I do not have any university data loaded yet. "
                "Please add .txt files inside the /data folder and call /reload, "
                "or visit https://www.bgsbu.ac.in."
            ),
            sources=[],
            found=False,
        )

    # Keep only the last few messages so follow-up questions ("and for MBA?") work
    recent_history = (request.history or [])[-MAX_HISTORY_MESSAGES:]

    # Only combine the previous user message when the new message looks like a true follow-up
    # (prevents short standalone questions like "hostel?" or "courses?" from staying stuck on B.Tech)
    follow_up_starters = (
        "and ", "or ", "what about", "how about", "also ", "for ", "same ",
        "uska", "uski", "iska", "iski", "aur ", "aur?", "it ", "that ", "this ",
    )
    lower_msg = user_message.lower()
    is_follow_up = lower_msg.startswith(follow_up_starters)

    search_query = user_message
    if recent_history and is_follow_up:
        last_user_msgs = [m.content.strip() for m in recent_history if m.role == "user"]
        if last_user_msgs:
            search_query = f"{last_user_msgs[-1]} {user_message}"

    # Retrieve top 4 relevant chunks from ChromaDB
    n_results = min(TOP_K_CHUNKS, collection.count())
    results = collection.query(query_texts=[search_query], n_results=n_results)

    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]

    # Format retrieved chunks clearly for Gemini and collect unique source filenames
    context_blocks: List[str] = []
    source_files: List[str] = []

    for idx, (doc, meta) in enumerate(zip(docs, metas), start=1):
        source_name = (meta or {}).get("source", "unknown.txt")
        if source_name not in source_files:
            source_files.append(source_name)
        context_blocks.append(f"[Source {idx}: {source_name}]\n{doc}")

    context_text = "\n\n---\n\n".join(context_blocks)

    # Format conversation history
    history_lines: List[str] = []
    for msg in recent_history:
        label = "User" if msg.role == "user" else "Assistant"
        history_lines.append(f"{label}: {msg.content.strip()}")
    history_text = "\n".join(history_lines) if history_lines else "(No previous messages)"

    prompt = (
        f"OFFICIAL CONTEXT:\n{context_text}\n\n"
        f"RECENT CONVERSATION:\n{history_text}\n\n"
        f"USER QUESTION:\n{user_message}\n\n"
        "Remember: Answer ONLY from OFFICIAL CONTEXT, in the same language the user used."
    )

    try:
        client = get_gemini_client()
        interaction = client.interactions.create(
            model=GEMINI_MODEL,
            system_instruction=SYSTEM_INSTRUCTION,
            input=prompt,
            store=False,
        )
        raw_answer = (interaction.output_text or "").strip()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not reach Gemini API: {exc}",
        )

    if not raw_answer:
        return ChatResponse(
            answer=(
                "I could not generate an answer right now. "
                "Please try again or contact the university office via https://www.bgsbu.ac.in."
            ),
            sources=[],
            found=False,
        )

    # Check if the AI flagged that the answer wasn't in our official data
    found = True
    clean_answer = raw_answer
    if raw_answer.startswith(NOT_FOUND_TAG):
        found = False
        clean_answer = raw_answer.replace(NOT_FOUND_TAG, "", 1).strip()

    return ChatResponse(
        answer=clean_answer,
        sources=source_files if found else [],
        found=found,
    )
