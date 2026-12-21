
import os
import json
import time
import hmac
import hashlib
import secrets
import random
from datetime import date
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation

from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel

# ==========================================
# TRANSFORMERS SLOTS - ONLINE SERVER V2.0
# Neon PostgreSQL edition
# ==========================================

app = FastAPI(title="Transformers Slots API")

DATABASE_URL = os.getenv("DATABASE_URL")
SECRET = os.getenv("SECRET_KEY")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is missing.")

if not SECRET or len(SECRET) < 32:
    raise RuntimeError("SECRET_KEY must be at least 32 characters.")

HOURLY_REWARD = 100
HOURLY_SECONDS = 3600
SPIN_COST = 50

CAPSULE_ODDS = {
    "Basic": 40,
    "Rare": 25,
    "Epic": 17,
    "Legendary": 11,
    "Mythic": 5,
    "Godly": 2
}

TRANSFORMERS = {
    "Common": [
        "Hound", "Brawn", "Blaster", "Perceptor", "Kup"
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
    with psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row
    ) as connection:
        yield connection


def initialise_database():
    with database() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS players (
            id BIGSERIAL PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            energon BIGINT NOT NULL DEFAULT 0,
            last_hourly DOUBLE PRECISION NOT NULL DEFAULT 0,
            spins BIGINT NOT NULL DEFAULT 0,
            created_at DOUBLE PRECISION NOT NULL
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS collection (
            player_id BIGINT NOT NULL REFERENCES players(id),
            transformer TEXT NOT NULL,
            rarity TEXT NOT NULL,
            obtained_at DOUBLE PRECISION NOT NULL,
            UNIQUE(player_id, transformer)
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id BIGSERIAL PRIMARY KEY,
            sender_id BIGINT NOT NULL REFERENCES players(id),
            target_id BIGINT NOT NULL REFERENCES players(id),
            offered TEXT NOT NULL,
            requested TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at DOUBLE PRECISION NOT NULL
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS showcases (
            player_id BIGINT PRIMARY KEY REFERENCES players(id),
            transformer TEXT NOT NULL
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS quiz_sessions (
            id TEXT PRIMARY KEY,
            player_id BIGINT NOT NULL REFERENCES players(id),
            questions TEXT NOT NULL,
            answers TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            quiz_date TEXT NOT NULL,
            UNIQUE(player_id, quiz_date)
        )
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

    return salt.hex() + ":" + hashed.hex()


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

    return (
        secrets.token_urlsafe(8) + "." +
        payload.encode().hex() + "." +
        signature
    )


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
                "SELECT * FROM players WHERE id=%s",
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
    return random.choices(
        list(options.keys()),
        weights=list(options.values()),
        k=1
    )[0]


def get_collection(player_id):
    with database() as db:
        rows = db.execute(
            """SELECT transformer, rarity
            FROM collection
            WHERE player_id=%s
            ORDER BY obtained_at""",
            (player_id,)
        ).fetchall()

    return [
        {
            "name": row["transformer"],
            "rarity": row["rarity"]
        }
        for row in rows
    ]


def owns_transformer(db, player_id, transformer):
    return db.execute(
        """SELECT 1 FROM collection
        WHERE player_id=%s AND transformer=%s""",
        (player_id, transformer)
    ).fetchone() is not None


def get_rarity(transformer):
    for rarity, bots in TRANSFORMERS.items():
        if transformer in bots:
            return rarity

    raise HTTPException(400, "Unknown Transformer.")


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/")
def home():
    return {
        "game": "Transformers Slots",
        "status": "online",
        "version": "2.0"
    }


@app.get("/api/v1/health")
def health():
    with database() as db:
        db.execute("SELECT 1")

    return {"status": "online"}


# ==========================================
# ACCOUNT REGISTRATION
# ==========================================

@app.post("/api/v1/auth/register")
def register(data: AccountRequest):
    username = data.username.strip()

    if len(username) < 3 or len(username) > 20:
        raise HTTPException(400, "Username must be 3-20 characters.")

    if not username.replace("_", "").isalnum():
        raise HTTPException(400, "Use letters, numbers or underscores.")

    if len(data.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")

    try:
        with database() as db:
            db.execute(
                """INSERT INTO players
                (username, password_hash, created_at)
                VALUES (%s, %s, %s)""",
                (
                    username,
                    hash_password(data.password),
                    time.time()
                )
            )
    except UniqueViolation:
        raise HTTPException(409, "Username already exists.")

    return {"message": "Account created successfully!"}


# ==========================================
# LOGIN
# ==========================================

@app.post("/api/v1/auth/login")
def login(data: AccountRequest):
    with database() as db:
        player = db.execute(
            "SELECT * FROM players WHERE LOWER(username)=LOWER(%s)",
            (data.username.strip(),)
        ).fetchone()

    if not player or not verify_password(
        data.password, player["password_hash"]
    ):
        raise HTTPException(401, "Incorrect username or password.")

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
            "SELECT * FROM players WHERE id=%s FOR UPDATE",
            (player["id"],)
        ).fetchone()

        remaining = HOURLY_SECONDS - (
            now - current["last_hourly"]
        )

        if current["last_hourly"] == 0 or remaining <= 0:
            db.execute(
                """UPDATE players
                SET energon=energon+%s, last_hourly=%s
                WHERE id=%s""",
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
            "next_claim_seconds": max(0, int(remaining))
        }


# ==========================================
# CAPSULE SPIN
# ==========================================

@app.post("/api/v1/game/spin")
def spin(authorization: str = Header(None)):
    player = authenticate(authorization)

    with database() as db:
        current = db.execute(
            "SELECT * FROM players WHERE id=%s FOR UPDATE",
            (player["id"],)
        ).fetchone()

        if current["energon"] < SPIN_COST:
            raise HTTPException(400, "Not enough Energon.")

        capsule = weighted_choice(CAPSULE_ODDS)
        rarity = weighted_choice(CAPSULE_CONTENTS[capsule])
        transformer = random.choice(TRANSFORMERS[rarity])

        duplicate = owns_transformer(
            db, player["id"], transformer
        )

        db.execute(
            """UPDATE players
            SET energon=energon-%s, spins=spins+1
            WHERE id=%s""",
            (SPIN_COST, player["id"])
        )

        if not duplicate:
            db.execute(
                """INSERT INTO collection
                (player_id, transformer, rarity, obtained_at)
                VALUES (%s, %s, %s, %s)""",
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
            WHERE player_id=%s AND quiz_date=%s""",
            (player["id"], today)
        ).fetchone()

        if existing:
            raise HTTPException(
                400, "Today's quiz has already been started."
            )

        selected = random.sample(QUIZ_BANK, 5)
        quiz_id = secrets.token_urlsafe(16)

        questions = [
            {"question": item[0], "options": item[1]}
            for item in selected
        ]

        answers = [item[2] for item in selected]

        db.execute(
            """INSERT INTO quiz_sessions
            (id, player_id, questions, answers, quiz_date)
            VALUES (%s, %s, %s, %s, %s)""",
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
            WHERE id=%s AND player_id=%s FOR UPDATE""",
            (data.quiz_id, player["id"])
        ).fetchone()

        if not session or session["completed"]:
            raise HTTPException(400, "Invalid or completed quiz.")

        correct_answers = json.loads(session["answers"])

        if len(data.answers) != len(correct_answers):
            raise HTTPException(400, "Answer all five questions.")

        correct = sum(
            1 for given, expected in zip(data.answers, correct_answers)
            if given.strip().lower() == expected.lower()
        )

        reward = 50 if correct == 5 else 0

        db.execute(
            "UPDATE quiz_sessions SET completed=1 WHERE id=%s",
            (data.quiz_id,)
        )

        if reward:
            db.execute(
                "UPDATE players SET energon=energon+%s WHERE id=%s",
                (reward, player["id"])
            )

        balance = db.execute(
            "SELECT energon FROM players WHERE id=%s",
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
            WHERE (t.sender_id=%s OR t.target_id=%s)
            AND t.status='pending'""",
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
            "SELECT * FROM players WHERE LOWER(username)=LOWER(%s)",
            (data.target_username.strip(),)
        ).fetchone()

        if not target or target["id"] == player["id"]:
            raise HTTPException(400, "Invalid target player.")

        if not owns_transformer(
            db, player["id"], data.offered_transformer
        ):
            raise HTTPException(400, "You don't own that Transformer.")

        if not owns_transformer(
            db, target["id"], data.requested_transformer
        ):
            raise HTTPException(400, "Target doesn't own requested Transformer.")

        db.execute(
            """INSERT INTO trades
            (sender_id, target_id, offered, requested, created_at)
            VALUES (%s, %s, %s, %s, %s)""",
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
            "SELECT * FROM trades WHERE id=%s FOR UPDATE",
            (trade_id,)
        ).fetchone()

        if not trade or trade["status"] != "pending":
            raise HTTPException(404, "Trade not found.")

        if data.action == "accept":
            if trade["target_id"] != player["id"]:
                raise HTTPException(403, "Not your trade.")

            if not owns_transformer(
                db, trade["sender_id"], trade["offered"]
            ) or not owns_transformer(
                db, trade["target_id"], trade["requested"]
            ):
                raise HTTPException(400, "Trade items unavailable.")

            rarity1 = get_rarity(trade["offered"])
            rarity2 = get_rarity(trade["requested"])

            db.execute(
                """DELETE FROM collection
                WHERE player_id=%s AND transformer=%s""",
                (trade["sender_id"], trade["offered"])
            )

            db.execute(
                """DELETE FROM collection
                WHERE player_id=%s AND transformer=%s""",
                (trade["target_id"], trade["requested"])
            )

            db.execute(
                """INSERT INTO collection
                (player_id, transformer, rarity, obtained_at)
                VALUES (%s, %s, %s, %s)""",
                (
                    trade["sender_id"],
                    trade["requested"],
                    rarity2,
                    time.time()
                )
            )

            db.execute(
                """INSERT INTO collection
                (player_id, transformer, rarity, obtained_at)
                VALUES (%s, %s, %s, %s)""",
                (
                    trade["target_id"],
                    trade["offered"],
                    rarity1,
                    time.time()
                )
            )

            db.execute(
                "UPDATE trades SET status='accepted' WHERE id=%s",
                (trade_id,)
            )

            return {"message": "Trade accepted!"}

        elif data.action == "cancel":
            if trade["sender_id"] != player["id"]:
                raise HTTPException(403, "Not your trade.")

            db.execute(
                "UPDATE trades SET status='cancelled' WHERE id=%s",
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

    with database() as db:
        if not owns_transformer(
            db, player["id"], data.transformer
        ):
            raise HTTPException(400, "You don't own that Transformer.")

        db.execute(
            """INSERT INTO showcases (player_id, transformer)
            VALUES (%s, %s)
            ON CONFLICT(player_id)
            DO UPDATE SET transformer=EXCLUDED.transformer""",
            (player["id"], data.transformer)
        )

    return {"message": "Showcase updated!"}
