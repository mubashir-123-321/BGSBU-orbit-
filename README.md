# BGSBU Orbit — AI University Assistant

**BGSBU Orbit** is a beginner-friendly AI chatbot prototype for **Baba Ghulam Shah Badshah University (BGSBU), Rajouri, J&K** ([bgsbu.ac.in](https://www.bgsbu.ac.in)).

It answers student and parent questions about **admissions, courses, fees, hostel, exams, departments, contacts, and notices** using **RAG (Retrieval-Augmented Generation)**:

1. Reads plain `.txt` files from the `data/` folder (one file per topic).
2. Splits them into searchable chunks and saves them in a local **ChromaDB** database.
3. When someone asks a question, retrieves the **4 most relevant chunks** and sends them with the question to the **Gemini API**.
4. Replies **only** from your `.txt` files (never guesses fees, dates, or names), in the **same language** the user used (**English, Hindi, or Hinglish**).
5. Shows the **source file name** under every answer and a **"Talk to office"** fallback when information isn't available.

---

## Folder Structure

```text
BGSBU-Orbit/
├── main.py              # Backend server (FastAPI + ChromaDB + Gemini API)
├── index.html           # Frontend floating chat widget (HTML + CSS + JS)
├── requirements.txt     # Python packages needed to run the backend
├── .env.example         # Template for your secret Gemini API key
├── .gitignore           # Keeps your secret .env key off GitHub
├── README.md            # This guide
├── chroma_db/           # Auto-created when the server starts
└── data/                # Official university info (.txt files)
    ├── admissions.txt   # Sample data for testing
    ├── courses.txt      # Sample data for testing
    ├── fees.txt         # Sample data for testing
    ├── hostel.txt       # Sample data for testing
    ├── exams.txt        # Sample data for testing
    └── contacts.txt     # Sample data for testing
```

---

## Step-by-Step Setup (Windows — No Experience Needed)

### Step 1: Open PowerShell inside this folder
1. Open the **BGSBU-Orbit** folder in File Explorer:
   `C:\Users\Mubashir dar\.gemini\antigravity\scratch\BGSBU-Orbit`
2. Click the address bar at the top, type `powershell`, and press **Enter**.
   A blue/black terminal window will open right inside this folder.

### Step 2: Create a virtual environment & install packages
Type these commands one by one and press **Enter** after each:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(If PowerShell blocks `Activate.ps1`, run this once first: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`)*

### Step 3: Add your free Gemini API key
1. Go to **[Google AI Studio](https://aistudio.google.com/apikey)** and create a free API key.
2. In PowerShell, copy the template file:
   ```powershell
   copy .env.example .env
   ```
3. Open the new `.env` file in Notepad:
   ```powershell
   notepad .env
   ```
4. Replace `your_gemini_api_key_here` with your real API key, then **Save** and close Notepad.

> **Important:** Never paste your API key into WhatsApp, slides, or GitHub! `.gitignore` automatically hides `.env` when you push to GitHub.

### Step 4: Start the backend server
In PowerShell (with `(.venv)` active), type:

```powershell
uvicorn main:app --reload
```

You should see a message like:
`[BGSBU Orbit] Loaded ... chunks from 6 files`
and `Uvicorn running on http://127.0.0.1:8000`.

Keep this PowerShell window open while using the chatbot!

### Step 5: Open the chat widget
Open your browser (Chrome/Edge) and go to:

**`http://127.0.0.1:8000`**

Click the teal/green **chat bubble** at the bottom right to start chatting!
*(You can also double-click `index.html` directly — it still connects to `http://127.0.0.1:8000/chat`.)*

---

## Demo Questions to Test (from the presentation)

Try asking:
1. **Admissions:** `How do I apply for admission?`
2. **Fees:** `What is the fee for B.Tech?`
3. **Follow-up memory:** `and for MBA?`
4. **Hindi / Hinglish:** `hostel ki fees kitni hai?` or `B.Tech ki fees kya hai?`
5. **"I don't know" test:** `Who will win the cricket match tomorrow?` (Should honestly say it doesn't know and show **Talk to office**!)

---

## How to Add or Update University Data (No Coding Needed!)

All sample files in `data/` currently contain **dummy/sample data** for testing.

1. Open the `data/` folder.
2. Edit any `.txt` file (for example `fees.txt`) or add a new `.txt` file (for example `library.txt` or `placements.txt`) with official info copied from `https://www.bgsbu.ac.in`.
   - Tip: Short `Q:` and `A:` pairs work best!
   - Add a `Last Updated:` date at the top of each file.
3. Tell the server to reload the data — either:
   - Restart the server (`Ctrl+C` then `uvicorn main:app --reload`), **or**
   - Run this in a second PowerShell window:
     ```powershell
     Invoke-RestMethod -Method Post http://127.0.0.1:8000/reload
     ```

The bot will immediately learn the new data!

---

## Quick Troubleshooting

- **`Gemini API key is missing`**: Make sure you copied `.env.example` to `.env`, replaced `your_gemini_api_key_here`, saved the file, and restarted `uvicorn`.
- **`Cannot connect to the backend server`**: Make sure PowerShell is still running `uvicorn main:app --reload`.
- **Check server health**: Open `http://127.0.0.1:8000/health` in your browser to see if your API key is detected and how many chunks are loaded.
- **Embedding on the university website later**: Host the backend online (e.g., Render/Railway/Cloud Run), update `API_URL` inside `index.html` to your live backend URL, and add the floating widget to the website.
