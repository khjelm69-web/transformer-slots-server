
import os
import json
import time
import hmac
import hashlib
import secrets
import sqlite3
import random
from datetime import date
from contextlib import contextmanager

from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel

# ==========================================
# TRANSFORMERS SLOTS - ONLINE SERVER V1.0
# ==========================================

app = FastAPI(title="Transformers Slots API")

DATABASE = os.getenv("DATABASE_PATH", "transformers_slots.db")
SECRET = os.getenv("SECRET_KEY", "development-only-change-this")

HOURLY_REWARD = 100
HOURLY_SECONDS = 3600
SPIN_COST = 50

# Capsule probabilities
CAPSULE_ODDS = {
    "Basic": 40,
    "Rare": 25,
    "Epic": 17,
    "Legendary": 11,
    "Mythic": 5,
    "Godly": 2
}

# Transformer collection
TRANSFORMERS = {
    "Common": [
        "Hound", "Brawn", "Blaster",
        "Perceptor", "Kup"
    ],
    "Rare": [
        "Sideswipe", "Jetfire", "Springer",
        "Skywarp", "Thundercracker"
    ],
    "Epic": [
        "Wheeljack", "Arcee", "Ultra Magnus",
        "Hot Rod", "Prowl"
    ],
    "Legendary": [
        "Ratchet", "Ironhide", "Shockwave",
        "Jazz", "Soundwave"
    ],
    "Mythic": [
        "Optimus Prime", "Megatron", "Bumblebee",
        "Starscream", "Grimlock"
    ],
    "Godly": ["Unicron"]
}

CAPSULE_CONTENTS = {
    "Basic": {"Common": 100},
    "Rare": {"Common": 70, "Rare": 30},
    "Epic": {"Common": 20, "Rare": 50, "Epic": 30},
    "Legendary": {"Rare": 20, "Epic": 50, "Legendary": 30},
    "Mythic": {"Legendary": 30, "Mythic": 60, "Godly": 10},
    "Godly": {"Legendary": 10, "Mythic": 60, "Godly": 30}
}

# ==========================================
# DATABASE
# ==========================================

@contextmanager
def database():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialise_database():
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE COLLATE NOCASE NOT NULL,
            password_hash TEXT NOT NULL,
            energon INTEGER NOT NULL DEFAULT 0,
            last_hourly REAL NOT NULL DEFAULT 0,
            spins INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS collection (
            player_id INTEGER NOT NULL,
            transformer TEXT NOT NULL,
            rarity TEXT NOT NULL,
            obtained_at REAL NOT NULL,
            UNIQUE(player_id, transformer),
            FOREIGN KEY(player_id) REFERENCES players(id)
        );

        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            offered TEXT NOT NULL,
            requested TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS showcases (
            player_id INTEGER PRIMARY KEY,
            transformer TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quiz_sessions (
            id TEXT PRIMARY KEY,
            player_id INTEGER NOT NULL,
            questions TEXT NOT NULL,
            answers TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            quiz_date TEXT NOT NULL
        );
        """)


initialise_database()


# ==========================================
# REQUEST MODELS
# ==========================================

class AccountRequest(BaseModel):
    username: str
    password: str


class QuizSubmit(BaseModel):
    quiz_id: str
    answers: list[str]


class TradeRequest(BaseModel):
    target_username: str
    offered_transformer: str
    requested_transformer: str


class TradeAction(BaseModel):
    action: str


class ShowcaseRequest(BaseModel):
    transformer: str


# ==========================================
# PASSWORDS AND AUTHENTICATION
# ==========================================

def hash_password(password):
    salt = secrets.token_bytes(16)
    hashed = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=16384,
        r=8,
        p=1
    )
    return (
        salt.hex() + ":" + hashed.hex()
    )


def verify_password(password, stored):
    try:
        salt_hex, hash_hex = stored.split(":")
        salt = bytes.fromhex(salt_hex)

        check = hashlib.scrypt(
            password.encode(),
            salt=salt,
            n=16384,
            r=8,
            p=1
        )

        return hmac.compare_digest(
            check.hex(), hash_hex
        )
    except Exception:
        return False


def create_token(player_id):
    expires = int(time.time()) + 86400
    payload = f"{player_id}:{expires}"
    signature = hmac.new(
        SECRET.encode(),
        payload.encode(),
        hashlib.sha256
    ).hexdigest()

    return secrets.token_urlsafe(8) + "." + (
        payload.encode().hex()
    ) + "." + signature


def authenticate(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please log in.")

    token = authorization[7:]

    try:
        nonce, encoded, signature = token.split(".")
        payload = bytes.fromhex(encoded).decode()
        player_id, expires = payload.split(":")
        player_id = int(player_id)
        expires = int(expires)

        expected = hmac.new(
            SECRET.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected):
            raise ValueError()

        if time.time() > expires:
            raise HTTPException(401, "Session expired.")

        with database() as db:
            player = db.execute(
                "SELECT * FROM players WHERE id=?",
                (player_id,)
            ).fetchone()

        if not player:
            raise HTTPException(401, "Player not found.")

        return player

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(401, "Invalid login token.")


# ==========================================
# GAME HELPERS
# ==========================================

def weighted_choice(options):
    items = list(options.keys())
    weights = list(options.values())
    return random.choices(items, weights=weights, k=1)[0]


def get_collection(player_id):
    with database() as db:
        rows = db.execute(
            "SELECT transformer, rarity FROM collection "
            "WHERE player_id=? ORDER BY obtained_at",
            (player_id,)
        ).fetchall()

    return [
        {"name": row["transformer"], "rarity": row["rarity"]}
        for row in rows
    ]


def owns_transformer(player_id, transformer):
    with database() as db:
        return db.execute(
            "SELECT 1 FROM collection "
            "WHERE player_id=? AND transformer=?",
            (player_id, transformer)
        ).fetchone() is not None


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/")
def home():
    return {
        "game": "Transformers Slots",
        "status": "online",
        "version": "1.0"
    }


@app.get("/api/v1/health")
def health():
    return {"status": "online"}


# ==========================================
# ACCOUNT REGISTRATION
# ==========================================

@app.post("/api/v1/auth/register")
def register(data: AccountRequest):

    username = data.username.strip()

    if len(username) < 3 or len(username) > 20:
        raise HTTPException(
            400, "Username must be 3-20 characters."
        )

    if not username.replace("_", "").isalnum():
        raise HTTPException(
            400, "Use letters, numbers or underscores."
        )

    if len(data.password) < 8:
        raise HTTPException(
            400, "Password must be at least 8 characters."
        )

    with database() as db:
        try:
            db.execute(
                """INSERT INTO players
                (username, password_hash, created_at)
                VALUES (?, ?, ?)""",
                (
                    username,
                    hash_password(data.password),
                    time.time()
                )
            )
        except sqlite3.IntegrityError:
            raise HTTPException(
                409, "Username already exists."
            )

    return {"message": "Account created successfully!"}


# ==========================================
# LOGIN
# ==========================================

@app.post("/api/v1/auth/login")
def login(data: AccountRequest):

    with database() as db:
        player = db.execute(
            "SELECT * FROM players WHERE username=?",
            (data.username.strip(),)
        ).fetchone()

    if not player or not verify_password(
        data.password, player["password_hash"]
    ):
        raise HTTPException(
            401, "Incorrect username or password."
        )

    return {
        "access_token": create_token(player["id"]),
        "token_type": "bearer",
        "username": player["username"]
    }


# ==========================================
# PLAYER PROFILE
# ==========================================

@app.get("/api/v1/player/me")
def profile(authorization: str = Header(None)):

    player = authenticate(authorization)
    collection = get_collection(player["id"])

    return {
        "username": player["username"],
        "energon": player["energon"],
        "spins": player["spins"],
        "collection_count": len(collection)
    }


@app.get("/api/v1/player/collection")
def collection(authorization: str = Header(None)):

    player = authenticate(authorization)
    bots = get_collection(player["id"])

    return {
        "collection": bots,
        "collection_count": len(bots)
    }


# ==========================================
# HOURLY ENERGON
# ==========================================

@app.post("/api/v1/game/hourly")
def hourly(authorization: str = Header(None)):

    player = authenticate(authorization)
    now = time.time()

    with database() as db:
        current = db.execute(
            "SELECT * FROM players WHERE id=?",
            (player["id"],)
        ).fetchone()

        remaining = HOURLY_SECONDS - (
            now - current["last_hourly"]
        )

        if current["last_hourly"] == 0 or remaining <= 0:

            db.execute(
                """UPDATE players
                SET energon=energon+?,
                    last_hourly=?
                WHERE id=?""",
                (HOURLY_REWARD, now, player["id"])
            )

            balance = current["energon"] + HOURLY_REWARD

            return {
                "message": "100 Energon claimed!",
                "energon": balance,
                "next_claim_seconds": HOURLY_SECONDS
            }

        return {
            "message": "Hourly reward not ready.",
            "energon": current["energon"],
            "next_claim_seconds": int(remaining)
        }


# ==========================================
# CAPSULE SPIN
# ==========================================

@app.post("/api/v1/game/spin")
def spin(authorization: str = Header(None)):

    player = authenticate(authorization)

    with database() as db:

        current = db.execute(
            "SELECT * FROM players WHERE id=?",
            (player["id"],)
        ).fetchone()

        if current["energon"] < SPIN_COST:
            raise HTTPException(
                400, "Not enough Energon."
            )

        # Server controls all random rewards.
        capsule = weighted_choice(CAPSULE_ODDS)
        rarity = weighted_choice(
            CAPSULE_CONTENTS[capsule]
        )
        transformer = random.choice(
            TRANSFORMERS[rarity]
        )

        duplicate = db.execute(
            """SELECT 1 FROM collection
            WHERE player_id=? AND transformer=?""",
            (player["id"], transformer)
        ).fetchone() is not None

        db.execute(
            """UPDATE players
            SET energon=energon-?,
                spins=spins+1
            WHERE id=?""",
            (SPIN_COST, player["id"])
        )

        if not duplicate:
            db.execute(
                """INSERT INTO collection
                (player_id, transformer, rarity, obtained_at)
                VALUES (?, ?, ?, ?)""",
                (
                    player["id"],
                    transformer,
                    rarity,
                    time.time()
                )
            )

        balance = current["energon"] - SPIN_COST

    return {
        "capsule": capsule,
        "transformer": transformer,
        "rarity": rarity,
        "duplicate": duplicate,
        "energon": balance
    }


# ==========================================
# DAILY QUIZ
# ==========================================

QUIZ_BANK = [
    ("What is Optimus Prime's faction?", ["Autobot", "Decepticon"], "Autobot"),
    ("Who leads the Decepticons?", ["Megatron", "Bumblebee"], "Megatron"),
    ("What is Bumblebee's usual vehicle form?", ["Car", "Aircraft"], "Car"),
    ("What faction does Starscream belong to?", ["Autobot", "Decepticon"], "Decepticon"),
    ("Which Transformer is known as a Dinobot?", ["Grimlock", "Ratchet"], "Grimlock"),
    ("Who is the Autobot medic in our collection?", ["Ratchet", "Unicron"], "Ratchet"),
    ("Which Transformer is a Godly rarity in this game?", ["Unicron", "Hound"], "Unicron")
]


@app.post("/api/v1/quiz/start")
def quiz_start(authorization: str = Header(None)):

    player = authenticate(authorization)
    today = str(date.today())

    with database() as db:
        existing = db.execute(
            """SELECT id FROM quiz_sessions
            WHERE player_id=? AND quiz_date=?""",
            (player["id"], today)
        ).fetchone()

        if existing:
            raise HTTPException(
                400, "Today's quiz has already been started."
            )

        selected = random.sample(QUIZ_BANK, 5)
        quiz_id = secrets.token_urlsafe(16)

        questions = [
            {
                "question": item[0],
                "options": item[1]
            }
            for item in selected
        ]

        answers = [item[2] for item in selected]

        db.execute(
            """INSERT INTO quiz_sessions
            (id, player_id, questions, answers, quiz_date)
            VALUES (?, ?, ?, ?, ?)""",
            (
                quiz_id,
                player["id"],
                json.dumps(questions),
                json.dumps(answers),
                today
            )
        )

    return {
        "quiz_id": quiz_id,
        "questions": questions
    }


@app.post("/api/v1/quiz/submit")
def quiz_submit(
    data: QuizSubmit,
    authorization: str = Header(None)
):

    player = authenticate(authorization)

    with database() as db:

        session = db.execute(
            """SELECT * FROM quiz_sessions
            WHERE id=? AND player_id=?""",
            (data.quiz_id, player["id"])
        ).fetchone()

        if not session or session["completed"]:
            raise HTTPException(400, "Invalid or completed quiz.")

        correct_answers = json.loads(session["answers"])

        if len(data.answers) != len(correct_answers):
            raise HTTPException(400, "Answer all five questions.")

        correct = sum(
            1 for given, expected in zip(
                data.answers, correct_answers
            )
            if given.strip().lower() == expected.lower()
        )

        reward = 50 if correct == 5 else 0

        db.execute(
            "UPDATE quiz_sessions SET completed=1 WHERE id=?",
            (data.quiz_id,)
        )

        if reward:
            db.execute(
                "UPDATE players SET energon=energon+? WHERE id=?",
                (reward, player["id"])
            )

        balance = db.execute(
            "SELECT energon FROM players WHERE id=?",
            (player["id"],)
        ).fetchone()["energon"]

    return {
        "message": "Quiz completed!",
        "correct": correct,
        "energon": balance,
        "reward": reward
    }


# ==========================================
# TRADING
# ==========================================

@app.get("/api/v1/trades")
def list_trades(authorization: str = Header(None)):

    player = authenticate(authorization)

    with database() as db:
        rows = db.execute(
            """SELECT t.*, s.username AS sender,
            p.username AS target
            FROM trades t
            JOIN players s ON t.sender_id=s.id
            JOIN players p ON t.target_id=p.id
            WHERE (sender_id=? OR target_id=?)
            AND status='pending'""",
            (player["id"], player["id"])
        ).fetchall()

    return {
        "trades": [
            {
                "id": row["id"],
                "sender": row["sender"],
                "target": row["target"],
                "offered": row["offered"],
                "requested": row["requested"],
                "status": row["status"]
            }
            for row in rows
        ]
    }


@app.post("/api/v1/trades")
def create_trade(
    data: TradeRequest,
    authorization: str = Header(None)
):

    player = authenticate(authorization)

    with database() as db:

        target = db.execute(
            "SELECT * FROM players WHERE username=?",
            (data.target_username,)
        ).fetchone()

        if not target or target["id"] == player["id"]:
            raise HTTPException(400, "Invalid target player.")

        if not owns_transformer(
            player["id"], data.offered_transformer
        ):
            raise HTTPException(400, "You don't own that Transformer.")

        if not owns_transformer(
            target["id"], data.requested_transformer
        ):
            raise HTTPException(400, "Target doesn't own requested Transformer.")

        db.execute(
            """INSERT INTO trades
            (sender_id, target_id, offered, requested, created_at)
            VALUES (?, ?, ?, ?, ?)""",
            (
                player["id"],
                target["id"],
                data.offered_transformer,
                data.requested_transformer,
                time.time()
            )
        )

    return {"message": "Trade offer created."}


@app.post("/api/v1/trades/{trade_id}")
def trade_action(
    trade_id: int,
    data: TradeAction,
    authorization: str = Header(None)
):

    player = authenticate(authorization)

    with database() as db:

        trade = db.execute(
            "SELECT * FROM trades WHERE id=?",
            (trade_id,)
        ).fetchone()

        if not trade or trade["status"] != "pending":
            raise HTTPException(404, "Trade not found.")

        if data.action == "accept":

            if trade["target_id"] != player["id"]:
                raise HTTPException(403, "Not your trade.")

            if not owns_transformer(
                trade["sender_id"], trade["offered"]
            ) or not owns_transformer(
                trade["target_id"], trade["requested"]
            ):
                raise HTTPException(400, "Trade items unavailable.")

            # Atomic swap within the database transaction.
            db.execute(
                "DELETE FROM collection WHERE player_id=? AND transformer=?",
                (trade["sender_id"], trade["offered"])
            )
            db.execute(
                "DELETE FROM collection WHERE player_id=? AND transformer=?",
                (trade["target_id"], trade["requested"])
            )

            rarity1 = next(
                r for r, bots in TRANSFORMERS.items()
                if trade["offered"] in bots
            )
            rarity2 = next(
                r for r, bots in TRANSFORMERS.items()
                if trade["requested"] in bots
            )

            db.execute(
                "INSERT INTO collection VALUES (?, ?, ?, ?)",
                (trade["sender_id"], trade["requested"], rarity2, time.time())
            )
            db.execute(
                "INSERT INTO collection VALUES (?, ?, ?, ?)",
                (trade["target_id"], trade["offered"], rarity1, time.time())
            )

            db.execute(
                "UPDATE trades SET status='accepted' WHERE id=?",
                (trade_id,)
            )

            return {"message": "Trade accepted!"}

        elif data.action == "cancel":

            if trade["sender_id"] != player["id"]:
                raise HTTPException(403, "Not your trade.")

            db.execute(
                "UPDATE trades SET status='cancelled' WHERE id=?",
                (trade_id,)
            )

            return {"message": "Trade cancelled."}

        else:
            raise HTTPException(400, "Unknown trade action.")


@app.delete("/api/v1/trades/{trade_id}")
def cancel_trade(
    trade_id: int,
    authorization: str = Header(None)
):
    return trade_action(
        trade_id,
        TradeAction(action="cancel"),
        authorization
    )


# ==========================================
# LEADERBOARDS
# ==========================================

@app.get("/api/v1/leaderboards")
def leaderboard():

    with database() as db:
        rows = db.execute(
            """SELECT p.username,
            COUNT(c.transformer) AS score
            FROM players p
            LEFT JOIN collection c ON p.id=c.player_id
            GROUP BY p.id
            ORDER BY score DESC, p.username ASC
            LIMIT 50"""
        ).fetchall()

    return {
        "players": [
            {
                "username": row["username"],
                "score": row["score"]
            }
            for row in rows
        ]
    }


# ==========================================
# SHOWCASES
# ==========================================

@app.get("/api/v1/showcases")
def showcases():

    with database() as db:
        rows = db.execute(
            """SELECT p.username, s.transformer
            FROM showcases s
            JOIN players p ON p.id=s.player_id"""
        ).fetchall()

    return {
        "showcases": [
            {
                "username": row["username"],
                "transformer": row["transformer"]
            }
            for row in rows
        ]
    }


@app.put("/api/v1/showcases")
def update_showcase(
    data: ShowcaseRequest,
    authorization: str = Header(None)
):

    player = authenticate(authorization)

    if not owns_transformer(player["id"], data.transformer):
        raise HTTPException(400, "You don't own that Transformer.")

    with database() as db:
        db.execute(
            """INSERT INTO showcases (player_id, transformer)
            VALUES (?, ?)
            ON CONFLICT(player_id)
            DO UPDATE SET transformer=excluded.transformer""",
            (player["id"], data.transformer)
        )

    return {"message": "Showcase updated!"}
