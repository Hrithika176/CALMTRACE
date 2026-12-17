
import os
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
DB = ROOT / "calmtrace.db"

app = FastAPI(title="CALMTRACE", version="2.0.0")

app.mount(
    "/static",
    StaticFiles(directory=ROOT / "static"),
    name="static"
)

# Hindsight configuration
HINDSIGHT_API_URL = os.getenv(
    "HINDSIGHT_API_URL", "https://api.hindsight.ai"
)
HINDSIGHT_API_KEY = os.getenv("HINDSIGHT_API_KEY", "")
HINDSIGHT_BANK_ID = os.getenv(
    "HINDSIGHT_BANK_ID", "calmtrace-demo"
)

# Gemini configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS people(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age TEXT,
            relationship TEXT,
            notes TEXT,
            created TEXT
        );

        CREATE TABLE IF NOT EXISTS incidents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,
            caregiver TEXT,
            observed_at TEXT,
            behaviour TEXT,
            context TEXT,
            factors TEXT,
            response TEXT,
            outcome TEXT,
            notes TEXT
        );

        CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,
            title TEXT,
            due TEXT,
            category TEXT,
            done INTEGER DEFAULT 0,
            created TEXT
        );

        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,
            sender TEXT,
            body TEXT,
            created TEXT
        );

        CREATE TABLE IF NOT EXISTS appointments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,
            title TEXT,
            when_at TEXT,
            notes TEXT
        );
        """)

        if c.execute(
            "SELECT COUNT(*) n FROM people"
        ).fetchone()["n"] == 0:
            c.execute(
                """INSERT INTO people
                (name,age,relationship,notes,created)
                VALUES(?,?,?,?,?)""",
                (
                    "Lakshmi (Demo Profile)",
                    "72",
                    "Mother",
                    "Synthetic demonstration profile.",
                    datetime.now(timezone.utc).isoformat()
                )
            )

            pid = c.execute(
                "SELECT id FROM people LIMIT 1"
            ).fetchone()["id"]

            c.execute(
                """INSERT INTO tasks
                (person_id,title,due,category,created)
                VALUES(?,?,?,?,?)""",
                (
                    pid,
                    "Check daily comfort and hydration",
                    "",
                    "Daily care",
                    datetime.now(timezone.utc).isoformat()
                )
            )


init()


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    age: str = ""
    relationship: str = ""
    notes: str = ""


class IncidentIn(BaseModel):
    person_id: int = 1
    caregiver: str = Field(min_length=1, max_length=100)
    behaviour: str = Field(min_length=3, max_length=1200)
    context: str = ""
    factors: str = ""
    response: str = ""
    outcome: str = ""
    notes: str = ""


class TaskIn(BaseModel):
    person_id: int = 1
    title: str = Field(min_length=2, max_length=180)
    due: str = ""
    category: str = "Care task"


class MessageIn(BaseModel):
    person_id: int = 1
    sender: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=1500)


class AppointmentIn(BaseModel):
    person_id: int = 1
    title: str = Field(min_length=2, max_length=180)
    when_at: str = ""
    notes: str = ""


class AssistantIn(BaseModel):
    person_id: int = 1
    question: str = Field(min_length=2, max_length=2000)


# Hindsight memory functions
def hindsight():
    if not HINDSIGHT_API_KEY:
        return None

    from hindsight_client import Hindsight

    return Hindsight(
        base_url=HINDSIGHT_API_URL,
        api_key=HINDSIGHT_API_KEY
    )


def memories_for(pid, query):
    if not HINDSIGHT_API_KEY:
        return []

    h = hindsight()

    result = h.recall(
        bank_id=f"{HINDSIGHT_BANK_ID}-person-{pid}",
        query=query,
        budget="mid"
    )

    output = []

    for item in getattr(result, "results", []) or []:
        output.append({
            "type": getattr(item, "type", "memory"),
            "text": getattr(item, "text", str(item))
        })

    return output


def retain(pid, content):
    if HINDSIGHT_API_KEY:
        hindsight().retain(
            bank_id=f"{HINDSIGHT_BANK_ID}-person-{pid}",
            content=content,
            context="CALMTRACE caregiver observations"
        )


def person(pid):
    with connect() as c:
        result = c.execute(
            "SELECT * FROM people WHERE id=?", (pid,)
        ).fetchone()

    if not result:
        raise HTTPException(404, "Person not found")

    return dict(result)


def rowdict(rows):
    return [dict(x) for x in rows]


def all_incidents(pid, search=""):
    with connect() as c:
        if search:
            q = f"%{search}%"
            rows = c.execute("""
                SELECT * FROM incidents
                WHERE person_id=?
                AND (
                    behaviour LIKE ? OR context LIKE ?
                    OR factors LIKE ? OR response LIKE ?
                    OR outcome LIKE ? OR caregiver LIKE ?
                )
                ORDER BY id DESC
            """, (pid, q, q, q, q, q, q)).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM incidents WHERE person_id=? ORDER BY id DESC",
                (pid,)
            ).fetchall()

    return rowdict(rows)


# Gemini AI function
def ask_gemini(question, care_context):
    if not GEMINI_API_KEY:
        raise HTTPException(
            503,
            "Gemini API key is not configured in Render."
        )

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{GEMINI_MODEL}:generateContent"
    )

    prompt = f"""

You are CALMTRACE, an advanced Adaptive AI Caregiver Assistant.

Your goal is to provide personalized, compassionate and practical support for caregivers looking after people with dementia or other age-related care needs.

Use the following individual care context:
{care_context}

Caregiver's question:
{question}

ADAPTIVE INTELLIGENCE INSTRUCTIONS:

1. Understand the caregiver's actual question before answering. Do not give the same generic response to every question.

2. Identify the situation and adapt your response to the specific concern, including:

- Memory loss and repeated questions
- Confusion and disorientation
- Asking to go home
- Aggression, anger and agitation
- Anxiety, fear and emotional distress
- Sleep disturbances and night-time wandering
- Refusal to eat or drink
- Personal hygiene and bathing difficulties
- Difficulty walking and fall prevention
- Communication problems
- Social isolation and loneliness
- Medication routine concerns
- Caregiver stress and burnout
- Daily activities and routine management
- Safety and supervision

3. If the caregiver describes an unusual or unexpected situation, analyse the details and provide relevant practical suggestions rather than forcing the question into a predefined category.

4. Personalize recommendations using the person's recorded care history, preferences, triggers and previous observations when available.

5. If information is missing, clearly mention what additional information would help. Never invent patient information.

6. Give step-by-step suggestions that caregivers can realistically follow.

7. Explain possible unmet needs such as pain, hunger, thirst, discomfort, tiredness, temperature, toileting needs or environmental stress.

8. Explain warning signs that require medical attention. Recommend urgent medical help for sudden severe confusion, stroke symptoms, breathing difficulty, serious injury or immediate danger.

9. Never diagnose medical conditions, prescribe medicines or recommend changing medication.

10. Use simple language, empathy and a respectful tone. Never blame or judge caregivers.

RESPONSE FORMAT:

1. Understanding the Situation
Briefly explain what may be happening.

2. Possible Reasons
List relevant possible causes based on the available context.

3. Recommended Actions
Provide practical, personalized, step-by-step suggestions.

4. What to Observe
Explain what the caregiver should monitor and record.

5. When to Seek Medical Help
Mention relevant warning signs and when professional help is needed.

6. Follow-up Question
Ask one useful question if additional information is needed.

IMPORTANT:
Adapt every answer to the actual question. Do not force irrelevant sections into the response. Prioritize the person's safety, dignity and comfort.

"""

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 800
        }
    }

    try:
        response = httpx.post(
            url,
            params={"key": GEMINI_API_KEY},
            json=payload,
            timeout=45
        )

        response.raise_for_status()
        data = response.json()

        return data["candidates"][0]["content"]["parts"][0]["text"]
    except httpx.HTTPStatusError as e:
            detail = e.response.text[:500]
            raise HTTPException(
                502,
                f"Gemini API returned {e.response.status_code}: {detail}"
            ) from e
    except (httpx.RequestError, KeyError, IndexError, ValueError) as e:
        raise HTTPException(
            502,
            "Could not get a response from Gemini."
        ) from e


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text()


@app.get("/api/status")
def status():
    return {
        "hindsight": bool(HINDSIGHT_API_KEY),
        "gemini": bool(GEMINI_API_KEY),
        "mode": "Gemini AI + Hindsight"
        if GEMINI_API_KEY and HINDSIGHT_API_KEY
        else "Configuration incomplete"
    }


@app.post("/api/assistant")
def assistant(x: AssistantIn):
    p = person(x.person_id)

    try:
        memories = memories_for(x.person_id, x.question)
    except Exception:
        memories = []

    context = json.dumps({
        "person": p,
        "relevant_previous_memories": memories
    }, ensure_ascii=False)

    answer = ask_gemini(x.question, context)

    return {
        "answer": answer,
        "memory_used": bool(memories),
        "ai_provider": "Google Gemini"
    }


@app.get("/api/people")
def people():
    with connect() as c:
        return rowdict(
            c.execute("SELECT * FROM people ORDER BY id").fetchall()
        )


@app.post("/api/people")
def add_person(x: PersonIn):
    with connect() as c:
        cur = c.execute(
            """INSERT INTO people
            (name,age,relationship,notes,created)
            VALUES(?,?,?,?,?)""",
            (
                x.name, x.age, x.relationship, x.notes,
                datetime.now(timezone.utc).isoformat()
            )
        )
        return {"id": cur.lastrowid}


@app.get("/api/summary")
def summary(pid: int = 1):
    p = person(pid)
    incidents = all_incidents(pid)

    with connect() as c:
        tasks = c.execute(
            "SELECT COUNT(*) n FROM tasks WHERE person_id=? AND done=0",
            (pid,)
        ).fetchone()["n"]

        messages = c.execute(
            "SELECT COUNT(*) n FROM messages WHERE person_id=?",
            (pid,)
        ).fetchone()["n"]

        appointments = c.execute(
            "SELECT COUNT(*) n FROM appointments WHERE person_id=?",
            (pid,)
        ).fetchone()["n"]

    return {
        "person": p,
        "incidents": len(incidents),
        "open_tasks": tasks,
        "messages": messages,
        "appointments": appointments,
        "recent": incidents[:4]
    }


@app.get("/api/incidents")
def get_incidents(pid: int = 1, q: str = ""):
    return all_incidents(pid, q)


@app.post("/api/incidents")
def add_incident(x: IncidentIn):
    p = person(x.person_id)
    now = datetime.now(timezone.utc).isoformat()

    content = (
        f"Care observation for {p['name']}, recorded by {x.caregiver}. "
        f"Behaviour: {x.behaviour}. Context: {x.context}. "
        f"Possible factors: {x.factors}. Response: {x.response}. "
        f"Outcome: {x.outcome}. Notes: {x.notes}. "
        "Caregiver observation only, not a diagnosis."
    )

    with connect() as c:
        cur = c.execute(
            """INSERT INTO incidents
            (person_id,caregiver,observed_at,behaviour,context,
            factors,response,outcome,notes)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                x.person_id, x.caregiver, now, x.behaviour,
                x.context, x.factors, x.response, x.outcome, x.notes
            )
        )

    try:
        retain(x.person_id, content)
    except Exception as e:
        raise HTTPException(
            502, f"Saved locally; Hindsight retain failed: {e}"
        )

    return {
        "id": cur.lastrowid,
        "memory": "Stored in Hindsight"
        if HINDSIGHT_API_KEY else "Saved locally"
    }


@app.get("/api/recall")
def recall(pid: int = 1, q: str = ""):
    if not q.strip():
        raise HTTPException(400, "Enter a search question")

    try:
        memories = memories_for(pid, q)

        if not HINDSIGHT_API_KEY:
            rows = all_incidents(pid, q)
            memories = [
                {
                    "type": "local record",
                    "text": (
                        f"{r['observed_at']}: {r['behaviour']}. "
                        f"Context: {r['context']}. "
                        f"Response: {r['response']}. "
                        f"Outcome: {r['outcome']}"
                    )
                }
                for r in rows
            ]

        return {
            "results": memories,
            "source": "Hindsight" if HINDSIGHT_API_KEY else "Local records"
        }

    except Exception as e:
        raise HTTPException(502, str(e))


@app.get("/api/tasks")
def tasks(pid: int = 1):
    with connect() as c:
        return rowdict(
            c.execute(
                "SELECT * FROM tasks WHERE person_id=? ORDER BY done,due,id DESC",
                (pid,)
            ).fetchall()
        )


@app.post("/api/tasks")
def add_task(x: TaskIn):
    person(x.person_id)

    with connect() as c:
        cur = c.execute(
            """INSERT INTO tasks
            (person_id,title,due,category,created)
            VALUES(?,?,?,?,?)""",
            (
                x.person_id, x.title, x.due, x.category,
                datetime.now(timezone.utc).isoformat()
            )
        )

    return {"id": cur.lastrowid}


@app.patch("/api/tasks/{tid}")
def toggle_task(tid: int):
    with connect() as c:
        r = c.execute(
            "SELECT done FROM tasks WHERE id=?", (tid,)
        ).fetchone()

        if not r:
            raise HTTPException(404, "Task not found")

        c.execute(
            "UPDATE tasks SET done=? WHERE id=?",
            (0 if r["done"] else 1, tid)
        )

    return {"ok": True}


@app.delete("/api/tasks/{tid}")
def delete_task(tid: int):
    with connect() as c:
        c.execute("DELETE FROM tasks WHERE id=?", (tid,))

    return {"ok": True}


@app.get("/api/messages")
def messages(pid: int = 1):
    with connect() as c:
        return rowdict(
            c.execute(
                "SELECT * FROM messages WHERE person_id=? ORDER BY id DESC LIMIT 100",
                (pid,)
            ).fetchall()
        )


@app.post("/api/messages")
def add_message(x: MessageIn):
    person(x.person_id)
    now = datetime.now(timezone.utc).isoformat()

    with connect() as c:
        cur = c.execute(
            """INSERT INTO messages
            (person_id,sender,body,created)
            VALUES(?,?,?,?)""",
            (x.person_id, x.sender, x.body, now)
        )

    return {"id": cur.lastrowid, "created": now}


@app.get("/api/appointments")
def appointments(pid: int = 1):
    with connect() as c:
        return rowdict(
            c.execute(
                "SELECT * FROM appointments WHERE person_id=? ORDER BY when_at",
                (pid,)
            ).fetchall()
        )


@app.post("/api/appointments")
def add_appointment(x: AppointmentIn):
    person(x.person_id)

    with connect() as c:
        cur = c.execute(
            """INSERT INTO appointments
            (person_id,title,when_at,notes)
            VALUES(?,?,?,?)""",
            (x.person_id, x.title, x.when_at, x.notes)
        )

    return {"id": cur.lastrowid}


@app.get("/api/handover")
def handover(pid: int = 1):
    p = person(pid)
    rows = list(reversed(all_incidents(pid)[:20]))

    lines = [
        f"CARE HANDOVER — {p['name']}",
        f"Generated {datetime.now().astimezone().strftime('%d %b %Y %I:%M %p')}",
        ""
    ]

    for r in rows:
        lines.extend([
            f"• {r['observed_at']} — {r['behaviour']}",
            f"  Context: {r['context'] or 'Not recorded'}; "
            f"possible factors (unconfirmed): {r['factors'] or 'Not recorded'}",
            f"  Response: {r['response'] or 'Not recorded'}; "
            f"outcome: {r['outcome'] or 'Not recorded'}"
        ])

    lines.append(
        "\nObservations are not diagnoses or confirmed causes. "
        "Review with the care team."
    )

    return {"text": "\n".join(lines)}
init()    
