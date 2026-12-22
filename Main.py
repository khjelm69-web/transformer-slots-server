#updated code

import os
import time
import random
import secrets
import hashlib
import hmac

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field


# ==========================================
# TRANSFORMERS SLOTS - ONLINE SERVER V1.2
# Website + multiplayer API + offer-based trading
# No admin accounts or special privileges
# ==========================================

app = FastAPI(title="Transformers Slots Online")
security = HTTPBearer()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is missing.")

HOURLY_REWARD = 100
HOURLY_SECONDS = 3600
SPIN_COST = 50
QUIZ_REWARD = 50

RARITIES = ["Common", "Rare", "Epic", "Legendary", "Mythic", "Godly"]

BOTS = {
    "Common": ["Hound", "Brawn", "Blaster", "Perceptor", "Kup"],
    "Rare": ["Sideswipe", "Jetfire", "Springer", "Skywarp", "Thundercracker"],
    "Epic": ["Wheeljack", "Arcee", "Ultra Magnus", "Hot Rod", "Prowl"],
    "Legendary": ["Ratchet", "Ironhide", "Shockwave", "Jazz", "Soundwave"],
    "Mythic": ["Optimus Prime", "Megatron", "Bumblebee", "Starscream", "Grimlock"],
    "Godly": ["Unicron"]
}

CAPSULE_ODDS = {
    "Basic": 40,
    "Rare": 25,
    "Epic": 17,
    "Legendary": 11,
    "Mythic": 5,
    "Godly": 2
}

CAPSULE_CONTENTS = {
    "Basic": {"Common": 100},
    "Rare": {"Common": 70, "Rare": 30},
    "Epic": {"Common": 20, "Rare": 50, "Epic": 30},
    "Legendary": {"Rare": 20, "Epic": 50, "Legendary": 30},
    "Mythic": {"Legendary": 30, "Mythic": 60, "Godly": 10},
    "Godly": {"Legendary": 10, "Mythic": 60, "Godly": 30}
}

QUIZ = [
    {"question": "What is Optimus Prime's faction?",
     "options": ["Autobot", "Decepticon", "Maximal"], "answer": 0},
    {"question": "Who is usually the leader of the Decepticons?",
     "options": ["Bumblebee", "Megatron", "Ratchet"], "answer": 1},
    {"question": "What is Bumblebee commonly known for transforming into?",
     "options": ["A car", "A plane", "A truck"], "answer": 0},
    {"question": "Which Transformer is a medic?",
     "options": ["Starscream", "Ratchet", "Soundwave"], "answer": 1},
    {"question": "Which character is a Dinobot?",
     "options": ["Grimlock", "Jazz", "Hound"], "answer": 0},
    {"question": "Who is associated with the cassette minions?",
     "options": ["Soundwave", "Ironhide", "Kup"], "answer": 0},
    {"question": "Which character is known for being a scientist?",
     "options": ["Shockwave", "Brawn", "Sideswipe"], "answer": 0},
    {"question": "What faction does Starscream belong to?",
     "options": ["Autobot", "Decepticon", "Maximal"], "answer": 1},
    {"question": "Which Transformer is known as the Wrecker?",
     "options": ["Springer", "Perceptor", "Blaster"], "answer": 0},
    {"question": "Who is the leader of the Autobots?",
     "options": ["Megatron", "Optimus Prime", "Unicron"], "answer": 1},
    {"question": "Which character is known for transforming into a cassette player?",
     "options": ["Soundwave", "Arcee", "Prowl"], "answer": 0},
    {"question": "Which Transformer is a giant planet-sized threat?",
     "options": ["Unicron", "Kup", "Brawn"], "answer": 0}
]


# ==========================================
# WEBSITE
# ==========================================

WEB_PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="theme-color" content="#071426">
<title>Transformers Slots Online</title>

<style>
* { box-sizing: border-box; }

body {
    margin: 0;
    background: #071426;
    color: #edf5ff;
    font-family: Arial, sans-serif;
}

header {
    padding: 22px 16px;
    background: linear-gradient(120deg, #071426, #123b68);
    border-bottom: 2px solid #168bce;
    text-align: center;
}

header h1 {
    margin: 0;
    font-size: 27px;
    letter-spacing: 1px;
}

header p {
    color: #9fc9ec;
    margin-bottom: 0;
}

#accountBar {
    display: none;
    padding: 12px;
    background: #10243b;
    text-align: center;
    border-bottom: 1px solid #244c70;
}

#accountBar span { margin: 0 10px; }

nav {
    display: flex;
    overflow-x: auto;
    gap: 8px;
    padding: 12px;
    background: #0b1d32;
    border-bottom: 1px solid #244c70;
}

nav button {
    flex-shrink: 0;
    min-height: 46px;
    padding: 10px 16px;
}

button {
    background: #1269a5;
    color: white;
    border: 1px solid #318ac4;
    border-radius: 9px;
    padding: 12px 17px;
    min-height: 46px;
    font-size: 15px;
    font-weight: bold;
    cursor: pointer;
    touch-action: manipulation;
}

button:hover { background: #1988ce; }
button:disabled { opacity: 0.5; cursor: not-allowed; }

button.active {
    background: #e0a52c;
    color: #101820;
    border-color: #ffd36a;
}

button.secondary {
    background: #253b53;
    border-color: #49627c;
}

button.danger {
    background: #8e3030;
    border-color: #bd5151;
}

button.success {
    background: #236c48;
    border-color: #42a878;
}

main {
    max-width: 1050px;
    margin: auto;
    padding: 18px;
}

.panel {
    display: none;
    background: #10243b;
    border: 1px solid #244c70;
    border-radius: 13px;
    padding: 20px;
    margin-bottom: 18px;
}

.panel.active { display: block; }

h2 {
    color: #65c5ff;
    margin-top: 0;
}

h3 { color: #f4c35e; }

input, select {
    width: 100%;
    padding: 13px;
    margin: 7px 0 13px;
    border-radius: 8px;
    border: 1px solid #46627e;
    background: #071426;
    color: white;
    font-size: 16px;
}

label {
    display: block;
    color: #b9d6ed;
    margin-top: 10px;
}

.stat {
    display: inline-block;
    background: #071426;
    border: 1px solid #285477;
    border-radius: 10px;
    padding: 15px;
    margin: 5px;
    min-width: 130px;
}

.stat strong {
    display: block;
    color: #f4c35e;
    font-size: 23px;
    margin-top: 5px;
}

.card {
    background: #0a1a2d;
    border: 1px solid #294a69;
    border-radius: 9px;
    padding: 13px;
    margin: 9px 0;
}

.result {
    text-align: center;
    padding: 25px 10px;
    background: #071426;
    border: 1px solid #3676a5;
    border-radius: 12px;
    margin-top: 18px;
}

.result strong {
    display: block;
    color: #f4c35e;
    font-size: 25px;
    margin: 10px;
}

.muted { color: #9bb4ca; }

.message {
    padding: 12px;
    margin: 12px 0;
    border-radius: 8px;
    background: #173d5b;
    display: none;
}

.option {
    display: block;
    padding: 12px;
    margin: 8px 0;
    background: #071426;
    border-radius: 8px;
    border: 1px solid #294a69;
}

.option input {
    width: auto;
    margin: 0 10px 0 0;
}

table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 12px;
}

th, td {
    text-align: left;
    padding: 11px 8px;
    border-bottom: 1px solid #294a69;
}

th { color: #65c5ff; }

footer {
    text-align: center;
    color: #7993aa;
    padding: 25px;
}

@media (max-width: 600px) {
    header h1 { font-size: 21px; }
    main { padding: 10px; }
    .panel { padding: 15px; }
    nav { padding: 8px; }
    nav button { padding: 10px 13px; font-size: 14px; }
    .stat { width: calc(50% - 15px); min-width: 0; }
    table { font-size: 13px; }
    th, td { padding: 8px 5px; }
}
</style>
</head>

<body>

<header>
    <h1>TRANSFORMERS SLOTS</h1>
    <p>ONLINE GAME • COLLECT • TRADE • COMPETE</p>
</header>

<div id="accountBar">
    <span id="usernameDisplay"></span>
    <span>Energon: <strong id="energonDisplay">0</strong></span>
    <button class="secondary" onclick="logout()">Log out</button>
</div>

<nav id="navigation" style="display:none">
    <button onclick="showPage('home',this)" class="active">Home</button>
    <button onclick="showPage('spin',this)">Slots</button>
    <button onclick="showPage('collection',this)">Collection</button>
    <button onclick="showPage('quiz',this)">Quiz</button>
    <button onclick="showPage('trading',this)">Trading</button>
    <button onclick="showPage('leaderboards',this)">Leaderboards</button>
    <button onclick="showPage('showcases',this)">Showcases</button>
</nav>

<main>
<div id="message" class="message"></div>

<section id="login" class="panel active">
    <h2>Welcome to Transformers Slots</h2>
    <p class="muted">Log in to your existing account or create a new one.</p>

    <h3>Log in</h3>
    <label>Username</label>
    <input id="loginUsername" maxlength="20" autocomplete="username">
    <label>Password</label>
    <input id="loginPassword" type="password" autocomplete="current-password">
    <button onclick="login()">Log in</button>

    <hr style="border-color:#294a69;margin:25px 0">

    <h3>Create an account</h3>
    <label>Username (3–20 characters)</label>
    <input id="registerUsername" maxlength="20" autocomplete="username">
    <label>Password (at least 8 characters)</label>
    <input id="registerPassword" type="password" autocomplete="new-password">
    <button onclick="register()">Create account</button>
</section>

<section id="home" class="panel">
    <h2>Command Centre</h2>
    <p>Welcome back, <strong id="homeUsername"></strong>.</p>

    <div class="stat">
        Your Energon
        <strong id="homeEnergon">0</strong>
    </div>

    <div class="stat">
        Collection
        <strong id="homeCollection">0</strong>
    </div>

    <div class="card">
        <h3>Hourly Energon</h3>
        <p>Collect 100 Energon every hour.</p>
        <button onclick="claimHourly()">Claim 100 Energon</button>
    </div>

    <div class="card">
        <h3>Quick links</h3>
        <button onclick="showPage('spin')">Open Slots</button>
        <button onclick="showPage('collection')">View Collection</button>
        <button onclick="showPage('quiz')">Take Quiz</button>
    </div>
</section>

<section id="spin" class="panel">
    <h2>Energon Slots</h2>
    <p>Each spin costs 50 Energon.</p>

    <div class="result">
        <h3>CAPSULE MACHINE</h3>
        <p>Ready to roll?</p>
        <button id="spinButton" onclick="spin()">SPIN — 50 ENERGON</button>
        <div id="spinResult"></div>
    </div>

    <h3>Capsule odds</h3>
    <div class="card">Basic: 40%</div>
    <div class="card">Rare: 25%</div>
    <div class="card">Epic: 17%</div>
    <div class="card">Legendary: 11%</div>
    <div class="card">Mythic: 5%</div>
    <div class="card">Godly: 2%</div>
</section>

<section id="collection" class="panel">
    <h2>Your Collection</h2>
    <p class="muted">All Transformers currently owned by your account.</p>
    <button onclick="loadCollection()">Refresh collection</button>
    <div id="collectionList"></div>
</section>

<section id="quiz" class="panel">
    <h2>Daily Transformers Quiz</h2>
    <p>Answer all five questions correctly to earn 50 Energon.</p>
    <button id="startQuizButton" onclick="startQuiz()">Start Quiz</button>
    <div id="quizArea"></div>
</section>

<section id="trading" class="panel">
    <h2>Trading Exchange</h2>
    <p class="muted">
        List a Transformer, receive offers, and decide which offer to accept.
    </p>

    <div class="card">
        <h3>List a Transformer</h3>
        <label>Choose a Transformer you own</label>
        <select id="tradeOffered"></select>
        <button onclick="createTrade()">Put Up for Trade</button>
    </div>

    <h3>Available Listings</h3>
    <button onclick="loadTrades()">Refresh listings</button>
    <div id="tradeList"></div>

    <h3>Your Incoming Offers</h3>
    <button onclick="loadMyOffers()">Refresh incoming offers</button>
    <div id="myOffers"></div>
</section>

<section id="leaderboards" class="panel">
    <h2>Leaderboards</h2>
    <button onclick="loadLeaderboards()">Refresh leaderboard</button>
    <div id="leaderboardList"></div>
</section>

<section id="showcases" class="panel">
    <h2>Transformer Showcases</h2>

    <div class="card">
        <h3>Set your showcase</h3>
        <label>Choose a Transformer you own</label>
        <select id="showcaseChoice"></select>
        <button onclick="setShowcase()">Update showcase</button>
    </div>

    <h3>Player showcases</h3>
    <button onclick="loadShowcases()">Refresh showcases</button>
    <div id="showcaseList"></div>
</section>
</main>

<footer>Transformers Slots Online</footer>

<script>
const API = "/api/v1";

let token = localStorage.getItem("transformers_token") || "";
let currentUsername = "";
let currentCollection = [];
let quizSession = null;
let currentTrades = [];

function message(text) {
    const box = document.getElementById("message");
    box.textContent = text;
    box.style.display = "block";
    window.scrollTo({top: 0, behavior: "smooth"});
}

function clearMessage() {
    document.getElementById("message").style.display = "none";
}

async function api(path, method="GET", body=null) {
    const headers = {};

    if (token) headers["Authorization"] = "Bearer " + token;
    if (body !== null) headers["Content-Type"] = "application/json";

    const options = {method, headers};
    if (body !== null) options.body = JSON.stringify(body);

    let response;

    try {
        response = await fetch(API + path, options);
    } catch (error) {
        throw new Error("Could not connect to the game server. Please try again.");
    }

    let data;

    try {
        data = await response.json();
    } catch (error) {
        throw new Error("The server returned an invalid response.");
    }

    if (!response.ok) {
        const detail = data.detail || "Something went wrong.";

        if (response.status === 401) {
            token = "";
            localStorage.removeItem("transformers_token");
        }

        throw new Error(detail);
    }

    return data;
}

function showPage(page, button=null) {
    document.querySelectorAll(".panel").forEach(p => {
        p.classList.remove("active");
    });

    const selected = document.getElementById(page);
    if (selected) selected.classList.add("active");

    document.querySelectorAll("nav button").forEach(b => {
        b.classList.remove("active");
    });

    if (button) {
        button.classList.add("active");
    } else {
        document.querySelectorAll("nav button").forEach(b => {
            if (b.textContent.toLowerCase() === page.toLowerCase()) {
                b.classList.add("active");
            }
        });
    }

    clearMessage();

    if (page === "collection") loadCollection();

    if (page === "trading") {
        loadCollection().then(() => {
            loadTrades();
            loadMyOffers();
        });
    }

    if (page === "leaderboards") loadLeaderboards();

    if (page === "showcases") {
        loadCollection();
        loadShowcases();
    }
}

function updateEnergon(amount) {
    document.getElementById("energonDisplay").textContent = amount;
    document.getElementById("homeEnergon").textContent = amount;
}

async function refreshPlayer() {
    const player = await api("/player/me");
    currentUsername = player.username;

    document.getElementById("usernameDisplay").textContent = player.username;
    document.getElementById("homeUsername").textContent = player.username;

    updateEnergon(player.energon);

    document.getElementById("accountBar").style.display = "block";
    document.getElementById("navigation").style.display = "flex";
    document.getElementById("login").classList.remove("active");

    showPage("home");
    await loadCollection();
}

async function login() {
    clearMessage();

    const username = document.getElementById("loginUsername").value.trim();
    const password = document.getElementById("loginPassword").value;

    if (!username || !password) {
        message("Enter your username and password.");
        return;
    }

    try {
        const data = await api("/auth/login", "POST", {username, password});
        token = data.token;
        localStorage.setItem("transformers_token", token);
        await refreshPlayer();
        message("Welcome back, " + data.player.username + "!");
    } catch (error) {
        message(error.message);
    }
}

async function register() {
    clearMessage();

    const username = document.getElementById("registerUsername").value.trim();
    const password = document.getElementById("registerPassword").value;

    if (!username || !password) {
        message("Enter a username and password.");
        return;
    }

    try {
        await api("/auth/register", "POST", {username, password});
        message("Account created! Now log in using your new account.");
        document.getElementById("loginUsername").value = username;
        document.getElementById("loginPassword").value = password;
    } catch (error) {
        message(error.message);
    }
}

async function logout() {
    try {
        await api("/auth/logout", "POST", {});
    } catch (error) {}

    token = "";
    currentUsername = "";
    localStorage.removeItem("transformers_token");

    document.getElementById("accountBar").style.display = "none";
    document.getElementById("navigation").style.display = "none";

    document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
    document.getElementById("login").classList.add("active");
    message("You have logged out.");
}

async function claimHourly() {
    try {
        const data = await api("/game/hourly", "POST", {});
        updateEnergon(data.energon);
        message("You received " + data.reward + " Energon!");
    } catch (error) {
        message(error.message);
    }
}

async function spin() {
    const button = document.getElementById("spinButton");
    const result = document.getElementById("spinResult");

    button.disabled = true;
    result.innerHTML = "<p>Rolling...</p>";

    try {
        const data = await api("/game/spin", "POST", {});
        updateEnergon(data.energon);

        result.innerHTML = `
            <div class="result">
                <p>CAPSULE: ${escapeHTML(data.capsule)}</p>
                <strong>${escapeHTML(data.transformer)}</strong>
                <p>Rarity: ${escapeHTML(data.rarity)}</p>
                <p>You now own: ${data.quantity}</p>
                <p>Remaining Energon: ${data.energon}</p>
            </div>`;

        await loadCollection();
    } catch (error) {
        result.textContent = error.message;
    }

    button.disabled = false;
}

async function loadCollection() {
    try {
        const data = await api("/player/collection");
        currentCollection = data.collection || [];

        document.getElementById("homeCollection").textContent =
            currentCollection.reduce((sum, item) => sum + item.quantity, 0);

        const list = document.getElementById("collectionList");

        if (!currentCollection.length) {
            list.innerHTML = "<p>You haven't collected any Transformers yet.</p>";
        } else {
            list.innerHTML = currentCollection.map(item => `
                <div class="card">
                    <strong>${escapeHTML(item.transformer)}</strong>
                    <span> — ${escapeHTML(item.rarity)}</span>
                    <p>Quantity: ${item.quantity}</p>
                </div>`).join("");
        }

        updateCollectionChoices();
    } catch (error) {
        message(error.message);
    }
}

function updateCollectionChoices() {
    const selects = [
        document.getElementById("tradeOffered"),
        document.getElementById("showcaseChoice")
    ];

    selects.forEach(select => {
        if (!select) return;

        const oldValue = select.value;
        select.innerHTML = "";

        if (!currentCollection.length) {
            select.innerHTML = '<option value="">No Transformers owned</option>';
            return;
        }

        currentCollection.forEach(item => {
            const option = document.createElement("option");
            option.value = item.transformer;
            option.textContent =
                item.transformer + " (" + item.rarity + ") x" + item.quantity;
            select.appendChild(option);
        });

        if (oldValue) select.value = oldValue;
    });
}

async function startQuiz() {
    const area = document.getElementById("quizArea");
    area.innerHTML = "";

    try {
        const data = await api("/quiz/start", "POST", {});
        quizSession = data.session_id;

        let html = "<form id='quizForm'>";

        data.questions.forEach((question, index) => {
            html += `
                <div class="card">
                    <h3>Question ${index + 1}</h3>
                    <p>${escapeHTML(question.question)}</p>`;

            question.options.forEach((option, optionIndex) => {
                html += `
                    <label class="option">
                        <input type="radio"
                            name="question${index}"
                            value="${optionIndex}"
                            required>
                        ${escapeHTML(option)}
                    </label>`;
            });

            html += "</div>";
        });

        html += '<button type="submit">Submit Answers</button></form>';
        area.innerHTML = html;

        document.getElementById("quizForm").addEventListener("submit", submitQuiz);
    } catch (error) {
        message(error.message);
    }
}

async function submitQuiz(event) {
    event.preventDefault();

    const answers = [];

    for (let i = 0; i < 5; i++) {
        const selected = document.querySelector(
            'input[name="question' + i + '"]:checked'
        );

        if (!selected) {
            message("Answer all five questions first.");
            return;
        }

        answers.push(parseInt(selected.value));
    }

    try {
        const data = await api("/quiz/submit", "POST", {
            session_id: quizSession,
            answers
        });

        updateEnergon(data.energon);

        document.getElementById("quizArea").innerHTML = `
            <div class="result">
                <h3>Quiz Results</h3>
                <strong>${data.correct} / ${data.total}</strong>
                <p>${data.rewarded
                    ? "Perfect score! You earned 50 Energon!"
                    : "You did not receive the daily reward."}</p>
            </div>`;

        quizSession = null;
    } catch (error) {
        message(error.message);
    }
}


// ==========================================
// NEW OFFER-BASED TRADING SYSTEM
// ==========================================

async function createTrade() {
    const offered = document.getElementById("tradeOffered").value;

    if (!offered) {
        message("Choose a Transformer you own.");
        return;
    }

    try {
        const data = await api("/trades", "POST", {offered});
        message(data.message);
        await loadTrades();
        await loadMyOffers();
    } catch (error) {
        message(error.message);
    }
}

async function loadTrades() {
    const list = document.getElementById("tradeList");

    try {
        const data = await api("/trades");
        currentTrades = data.trades || [];

        if (!currentTrades.length) {
            list.innerHTML = "<p>No open listings right now.</p>";
            return;
        }

        list.innerHTML = currentTrades.map(trade => {
            const ownTrade = trade.owner === currentUsername;

            let controls = "";

            if (ownTrade) {
                controls = `
                    <p>Pending offers: ${trade.offer_count || 0}</p>
                    <button onclick="viewOffers(${trade.id})">View Offers</button>
                    <button class="danger" onclick="cancelTrade(${trade.id})">
                        Cancel Listing
                    </button>`;
            } else {
                const options = currentCollection.map(item => `
                    <option value="${escapeHTML(item.transformer)}">
                        ${escapeHTML(item.transformer)} (${escapeHTML(item.rarity)}) x${item.quantity}
                    </option>`).join("");

                controls = currentCollection.length ? `
                    <label>Choose your offer</label>
                    <select id="offerChoice${trade.id}">${options}</select>
                    <button onclick="makeOffer(${trade.id})">Send Offer</button>
                ` : "<p>You need a Transformer to make an offer.</p>";
            }

            return `
                <div class="card">
                    <h3>Listing #${trade.id}</h3>
                    <p>Owner: ${escapeHTML(trade.owner)}</p>
                    <p>Offering: <strong>${escapeHTML(trade.offered)}</strong></p>
                    ${controls}
                </div>`;
        }).join("");
    } catch (error) {
        message(error.message);
    }
}

async function makeOffer(tradeId) {
    const select = document.getElementById("offerChoice" + tradeId);
    const offered = select ? select.value : "";

    if (!offered) {
        message("Choose a Transformer to offer.");
        return;
    }

    try {
        const data = await api(
            "/trades/" + tradeId + "/offers",
            "POST",
            {offered}
        );

        message(data.message);
        await loadTrades();
        await loadMyOffers();
    } catch (error) {
        message(error.message);
    }
}

async function viewOffers(tradeId) {
    const list = document.getElementById("myOffers");

    try {
        const data = await api("/trades/" + tradeId + "/offers");

        if (!data.offers.length) {
            list.innerHTML = "<p>No offers have been made on this listing yet.</p>";
            return;
        }

        list.innerHTML = `
            <h3>Offers for Listing #${tradeId}</h3>
            ${data.offers.map(offer => `
                <div class="card">
                    <p>Player: <strong>${escapeHTML(offer.username)}</strong></p>
                    <p>Offering: <strong>${escapeHTML(offer.offered)}</strong></p>
                    <p>Status: ${escapeHTML(offer.status)}</p>
                    ${offer.status === "Pending" ? `
                        <button class="success" onclick="acceptOffer(${offer.id})">
                            Accept Offer
                        </button>
                        <button class="danger" onclick="declineOffer(${offer.id})">
                            Decline Offer
                        </button>` : ""}
                </div>`).join("")}`;
    } catch (error) {
        message(error.message);
    }
}

async function loadMyOffers() {
    const list = document.getElementById("myOffers");

    try {
        const data = await api("/trades");
        const ownListings = (data.trades || []).filter(
            trade => trade.owner === currentUsername
        );

        if (!ownListings.length) {
            list.innerHTML = "<p>You have no active listings.</p>";
            return;
        }

        let html = "";

        for (const trade of ownListings) {
            const offerData = await api("/trades/" + trade.id + "/offers");

            html += `<div class="card">
                <h3>Listing #${trade.id}: ${escapeHTML(trade.offered)}</h3>`;

            if (!offerData.offers.length) {
                html += "<p>No offers yet.</p>";
            } else {
                html += offerData.offers.map(offer => `
                    <div class="card">
                        <p>Player: <strong>${escapeHTML(offer.username)}</strong></p>
                        <p>Offering: <strong>${escapeHTML(offer.offered)}</strong></p>
                        <p>Status: ${escapeHTML(offer.status)}</p>
                        ${offer.status === "Pending" ? `
                            <button class="success" onclick="acceptOffer(${offer.id})">
                                Accept
                            </button>
                            <button class="danger" onclick="declineOffer(${offer.id})">
                                Decline
                            </button>` : ""}
                    </div>`).join("");
            }

            html += `<button class="secondary" onclick="viewOffers(${trade.id})">
                View this listing's offers
            </button></div>`;
        }

        list.innerHTML = html;
    } catch (error) {
        message(error.message);
    }
}

async function acceptOffer(offerId) {
    if (!confirm("Accept this offer and swap the Transformers?")) return;

    try {
        const data = await api("/trades/offers/accept", "POST", {
            offer_id: offerId
        });

        message(data.message);
        await loadCollection();
        await loadTrades();
        await loadMyOffers();
    } catch (error) {
        message(error.message);
    }
}

async function declineOffer(offerId) {
    if (!confirm("Decline this offer?")) return;

    try {
        const data = await api("/trades/offers/decline", "POST", {
            offer_id: offerId
        });

        message(data.message);
        await loadTrades();
        await loadMyOffers();
    } catch (error) {
        message(error.message);
    }
}

async function cancelTrade(id) {
    if (!confirm("Cancel this listing?")) return;

    try {
        const data = await api("/trades/cancel", "POST", {
            trade_id: id
        });

        message(data.message);
        await loadTrades();
        await loadMyOffers();
    } catch (error) {
        message(error.message);
    }
}


// ==========================================
// LEADERBOARDS
// ==========================================

async function loadLeaderboards() {
    const list = document.getElementById("leaderboardList");

    try {
        const data = await api("/leaderboards");

        if (!data.leaderboard.length) {
            list.innerHTML = "<p>No players yet.</p>";
            return;
        }

        list.innerHTML = `
            <table>
                <tr>
                    <th>Rank</th>
                    <th>Player</th>
                    <th>Transformers</th>
                    <th>Energon</th>
                </tr>
                ${data.leaderboard.map((player, index) => `
                    <tr>
                        <td>${index + 1}</td>
                        <td>${escapeHTML(player.username)}</td>
                        <td>${player.total_transformers}</td>
                        <td>${player.energon}</td>
                    </tr>`).join("")}
            </table>`;
    } catch (error) {
        message(error.message);
    }
}


// ==========================================
// SHOWCASES
// ==========================================

async function setShowcase() {
    const transformer = document.getElementById("showcaseChoice").value;

    if (!transformer) {
        message("Choose a Transformer first.");
        return;
    }

    try {
        const data = await api("/showcases", "POST", {transformer});
        message(data.message);
        loadShowcases();
    } catch (error) {
        message(error.message);
    }
}

async function loadShowcases() {
    const list = document.getElementById("showcaseList");

    try {
        const data = await api("/showcases");

        if (!data.showcases.length) {
            list.innerHTML = "<p>No player showcases yet.</p>";
            return;
        }

        list.innerHTML = data.showcases.map(item => `
            <div class="card">
                <strong>${escapeHTML(item.username)}</strong>
                <p>Showcasing: ${escapeHTML(item.showcase)}</p>
            </div>`).join("");
    } catch (error) {
        message(error.message);
    }
}

function escapeHTML(value) {
    return String(value).replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[character]);
}

async function startApp() {
    if (!token) return;

    try {
        await refreshPlayer();
    } catch (error) {
        token = "";
        localStorage.removeItem("transformers_token");
    }
}

startApp();
</script>
</body>
</html>
"""


# ==========================================
# DATABASE
# ==========================================

def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def setup_database():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS players (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                energon INTEGER NOT NULL DEFAULT 100,
                last_hourly DOUBLE PRECISION NOT NULL DEFAULT 0,
                last_quiz DATE,
                showcase TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS collection (
                player_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
                transformer TEXT NOT NULL,
                rarity TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (player_id, transformer)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS tokens (
                token_hash TEXT PRIMARY KEY,
                player_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
                expires_at DOUBLE PRECISION NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id SERIAL PRIMARY KEY,
                owner_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
                offered TEXT NOT NULL,
                requested TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS trade_offers (
                id SERIAL PRIMARY KEY,
                trade_id INTEGER REFERENCES trades(id) ON DELETE CASCADE,
                player_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
                offered TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS quiz_sessions (
                id TEXT PRIMARY KEY,
                player_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
                questions JSONB NOT NULL,
                created_at DOUBLE PRECISION NOT NULL
            )
        """)


@app.on_event("startup")
def startup():
    setup_database()


# ==========================================
# PASSWORDS AND LOGIN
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
        expected = bytes.fromhex(hash_hex)

        actual = hashlib.scrypt(
            password.encode(),
            salt=salt,
            n=16384,
            r=8,
            p=1
        )

        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def current_player(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    token = credentials.credentials

    with db() as con:
        row = con.execute("""
            SELECT players.id, players.username, players.energon,
                   players.last_hourly, players.last_quiz,
                   players.showcase
            FROM tokens
            JOIN players ON players.id = tokens.player_id
            WHERE tokens.token_hash = %s
              AND tokens.expires_at > %s
        """, (token_hash(token), time.time())).fetchone()

    if not row:
        raise HTTPException(401, "Invalid or expired login. Please log in again.")

    return row


class AccountRequest(BaseModel):
    username: str = Field(min_length=3, max_length=20)
    password: str = Field(min_length=8, max_length=128)


class QuizSubmit(BaseModel):
    session_id: str
    answers: list[int] = Field(min_length=5, max_length=5)


class TradeListingRequest(BaseModel):
    offered: str


class TradeOfferRequest(BaseModel):
    offered: str


class TradeAction(BaseModel):
    trade_id: int


class TradeOfferAction(BaseModel):
    offer_id: int


class ShowcaseRequest(BaseModel):
    transformer: str


# ==========================================
# ACCOUNT ROUTES
# ==========================================

@app.post("/api/v1/auth/register")
def register(data: AccountRequest):
    username = data.username.strip()

    if not username or not username.replace("_", "").isalnum():
        raise HTTPException(
            400,
            "Username can only contain letters, numbers and underscores."
        )

    if len(username) < 3:
        raise HTTPException(400, "Username must have at least 3 characters.")

    with db() as con:
        existing = con.execute(
            "SELECT id FROM players WHERE LOWER(username) = LOWER(%s)",
            (username,)
        ).fetchone()

        if existing:
            raise HTTPException(409, "That username is already taken.")

        player = con.execute("""
            INSERT INTO players (username, password_hash)
            VALUES (%s, %s)
            RETURNING id, username, energon
        """, (username, hash_password(data.password))).fetchone()

    return {"message": "Account created", "player": player}


@app.post("/api/v1/auth/login")
def login(data: AccountRequest):
    with db() as con:
        player = con.execute("""
            SELECT id, username, password_hash, energon
            FROM players
            WHERE LOWER(username) = LOWER(%s)
        """, (data.username.strip(),)).fetchone()

        if not player or not verify_password(
            data.password, player["password_hash"]
        ):
            raise HTTPException(401, "Incorrect username or password.")

        token = secrets.token_urlsafe(32)

        con.execute("""
            INSERT INTO tokens (token_hash, player_id, expires_at)
            VALUES (%s, %s, %s)
        """, (
            token_hash(token),
            player["id"],
            time.time() + 30 * 86400
        ))

    return {
        "token": token,
        "player": {
            "id": player["id"],
            "username": player["username"],
            "energon": player["energon"]
        }
    }


@app.post("/api/v1/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    with db() as con:
        con.execute(
            "DELETE FROM tokens WHERE token_hash = %s",
            (token_hash(credentials.credentials),)
        )

    return {"message": "Logged out"}


@app.get("/api/v1/player/me")
def me(player=Depends(current_player)):
    return dict(player)


# ==========================================
# COLLECTION
# ==========================================

def get_collection(con, player_id):
    return con.execute("""
        SELECT transformer, rarity, quantity
        FROM collection
        WHERE player_id = %s
        ORDER BY
            CASE rarity
                WHEN 'Godly' THEN 1
                WHEN 'Mythic' THEN 2
                WHEN 'Legendary' THEN 3
                WHEN 'Epic' THEN 4
                WHEN 'Rare' THEN 5
                ELSE 6
            END,
            transformer
    """, (player_id,)).fetchall()


def owns(con, player_id, transformer):
    row = con.execute("""
        SELECT quantity FROM collection
        WHERE player_id = %s AND transformer = %s
    """, (player_id, transformer)).fetchone()

    return bool(row and row["quantity"] > 0)


def add_bot(con, player_id, transformer, rarity):
    con.execute("""
        INSERT INTO collection (player_id, transformer, rarity, quantity)
        VALUES (%s, %s, %s, 1)
        ON CONFLICT (player_id, transformer)
        DO UPDATE SET quantity = collection.quantity + 1
    """, (player_id, transformer, rarity))


def remove_bot(con, player_id, transformer):
    row = con.execute("""
        SELECT quantity FROM collection
        WHERE player_id = %s AND transformer = %s
        FOR UPDATE
    """, (player_id, transformer)).fetchone()

    if not row or row["quantity"] <= 0:
        return False

    if row["quantity"] <= 1:
        con.execute("""
            DELETE FROM collection
            WHERE player_id = %s AND transformer = %s
        """, (player_id, transformer))
    else:
        con.execute("""
            UPDATE collection SET quantity = quantity - 1
            WHERE player_id = %s AND transformer = %s
        """, (player_id, transformer))

    return True


def find_rarity(name):
    for rarity, names in BOTS.items():
        if name in names:
            return rarity
    raise ValueError("Unknown Transformer.")


@app.get("/api/v1/player/collection")
def collection(player=Depends(current_player)):
    with db() as con:
        items = get_collection(con, player["id"])

    return {"collection": items}


# ==========================================
# HOURLY ENERGON
# ==========================================

@app.post("/api/v1/game/hourly")
def hourly(player=Depends(current_player)):
    now = time.time()

    with db() as con:
        row = con.execute("""
            SELECT energon, last_hourly FROM players
            WHERE id = %s FOR UPDATE
        """, (player["id"],)).fetchone()

        remaining = HOURLY_SECONDS - (now - row["last_hourly"])

        if remaining > 0:
            raise HTTPException(
                400,
                f"Next reward available in {int(remaining)} seconds."
            )

        con.execute("""
            UPDATE players
            SET energon = energon + %s, last_hourly = %s
            WHERE id = %s
        """, (HOURLY_REWARD, now, player["id"]))

        balance = row["energon"] + HOURLY_REWARD

    return {"reward": HOURLY_REWARD, "energon": balance}


# ==========================================
# SLOTS AND CAPSULES
# ==========================================

def weighted_choice(weights):
    return random.choices(
        list(weights.keys()),
        weights=list(weights.values()),
        k=1
    )[0]


@app.post("/api/v1/game/spin")
def spin(player=Depends(current_player)):
    with db() as con:
        row = con.execute("""
            SELECT energon FROM players
            WHERE id = %s FOR UPDATE
        """, (player["id"],)).fetchone()

        if row["energon"] < SPIN_COST:
            raise HTTPException(400, "Not enough Energon.")

        capsule = weighted_choice(CAPSULE_ODDS)
        rarity = weighted_choice(CAPSULE_CONTENTS[capsule])
        transformer = random.choice(BOTS[rarity])

        con.execute("""
            UPDATE players SET energon = energon - %s
            WHERE id = %s
        """, (SPIN_COST, player["id"]))

        add_bot(con, player["id"], transformer, rarity)

        balance = row["energon"] - SPIN_COST

        item = con.execute("""
            SELECT quantity FROM collection
            WHERE player_id = %s AND transformer = %s
        """, (player["id"], transformer)).fetchone()

    return {
        "capsule": capsule,
        "transformer": transformer,
        "rarity": rarity,
        "quantity": item["quantity"],
        "energon": balance
    }


# ==========================================
# DAILY QUIZ
# ==========================================

@app.post("/api/v1/quiz/start")
def quiz_start(player=Depends(current_player)):
    questions = random.sample(QUIZ, 5)
    session_id = secrets.token_urlsafe(20)

    with db() as con:
        con.execute("""
            INSERT INTO quiz_sessions (id, player_id, questions, created_at)
            VALUES (%s, %s, %s, %s)
        """, (
            session_id,
            player["id"],
            Jsonb(questions),
            time.time()
        ))

    public_questions = [
        {"question": q["question"], "options": q["options"]}
        for q in questions
    ]

    return {"session_id": session_id, "questions": public_questions}


@app.post("/api/v1/quiz/submit")
def quiz_submit(data: QuizSubmit, player=Depends(current_player)):
    with db() as con:
        session = con.execute("""
            SELECT questions, created_at
            FROM quiz_sessions
            WHERE id = %s AND player_id = %s
        """, (data.session_id, player["id"])).fetchone()

        if not session:
            raise HTTPException(404, "Quiz session not found.")

        if time.time() - session["created_at"] > 3600:
            raise HTTPException(400, "Quiz session expired.")

        questions = session["questions"]

        correct = sum(
            1 for i, q in enumerate(questions)
            if data.answers[i] == q["answer"]
        )

        today = time.strftime("%Y-%m-%d", time.gmtime())

        row = con.execute("""
            SELECT last_quiz, energon FROM players
            WHERE id = %s FOR UPDATE
        """, (player["id"],)).fetchone()

        rewarded = False

        if correct == 5 and str(row["last_quiz"]) != today:
            con.execute("""
                UPDATE players
                SET energon = energon + %s, last_quiz = CURRENT_DATE
                WHERE id = %s
            """, (QUIZ_REWARD, player["id"]))
            rewarded = True

        balance = row["energon"] + (QUIZ_REWARD if rewarded else 0)

        # A quiz session can only be submitted once.
        con.execute(
            "DELETE FROM quiz_sessions WHERE id = %s",
            (data.session_id,)
        )

    return {
        "correct": correct,
        "total": 5,
        "rewarded": rewarded,
        "reward": QUIZ_REWARD if rewarded else 0,
        "energon": balance
    }


# ==========================================
# OFFER-BASED TRADING
# ==========================================

@app.get("/api/v1/trades")
def list_trades(player=Depends(current_player)):
    with db() as con:
        rows = con.execute("""
            SELECT
                trades.id,
                players.username AS owner,
                trades.offered,
                trades.status,
                COUNT(trade_offers.id) FILTER (
                    WHERE trade_offers.status = 'Pending'
                ) AS offer_count
            FROM trades
            JOIN players ON players.id = trades.owner_id
            LEFT JOIN trade_offers ON trade_offers.trade_id = trades.id
            WHERE trades.status = 'Open'
            GROUP BY trades.id, players.username
            ORDER BY trades.created_at DESC
        """).fetchall()

    return {"trades": rows}


@app.post("/api/v1/trades")
def create_trade(
    data: TradeListingRequest,
    player=Depends(current_player)
):
    try:
        find_rarity(data.offered)
    except ValueError:
        raise HTTPException(400, "That Transformer is not in the game.")

    with db() as con:
        if not owns(con, player["id"], data.offered):
            raise HTTPException(
                400,
                "You don't own the Transformer you're listing."
            )

        # Do not allow more active listings than owned copies.
        count = con.execute("""
            SELECT COUNT(*) AS total
            FROM trades
            WHERE owner_id = %s
              AND offered = %s
              AND status = 'Open'
        """, (player["id"], data.offered)).fetchone()["total"]

        owned = con.execute("""
            SELECT quantity FROM collection
            WHERE player_id = %s AND transformer = %s
        """, (player["id"], data.offered)).fetchone()["quantity"]

        if count >= owned:
            raise HTTPException(
                400,
                "You already have all your copies of this Transformer listed."
            )

        con.execute("""
            INSERT INTO trades (owner_id, offered, requested)
            VALUES (%s, %s, %s)
        """, (player["id"], data.offered, ""))

    return {"message": "Your Transformer has been listed for trade."}


@app.post("/api/v1/trades/{trade_id}/offers")
def make_trade_offer(
    trade_id: int,
    data: TradeOfferRequest,
    player=Depends(current_player)
):
    try:
        find_rarity(data.offered)
    except ValueError:
        raise HTTPException(400, "That Transformer is not in the game.")

    with db() as con:
        trade = con.execute("""
            SELECT * FROM trades
            WHERE id = %s AND status = 'Open'
            FOR UPDATE
        """, (trade_id,)).fetchone()

        if not trade:
            raise HTTPException(404, "This listing is no longer available.")

        if trade["owner_id"] == player["id"]:
            raise HTTPException(400, "You cannot offer on your own listing.")

        if data.offered == trade["offered"]:
            raise HTTPException(
                400,
                "Choose a different Transformer from the one being listed."
            )

        if not owns(con, player["id"], data.offered):
            raise HTTPException(
                400,
                "You don't own the Transformer you're offering."
            )

        existing = con.execute("""
            SELECT id FROM trade_offers
            WHERE trade_id = %s
              AND player_id = %s
              AND status = 'Pending'
        """, (trade_id, player["id"])).fetchone()

        if existing:
            raise HTTPException(
                400,
                "You already have a pending offer on this listing."
            )

        con.execute("""
            INSERT INTO trade_offers
                (trade_id, player_id, offered)
            VALUES (%s, %s, %s)
        """, (trade_id, player["id"], data.offered))

    return {"message": "Your offer has been sent."}


@app.get("/api/v1/trades/{trade_id}/offers")
def list_trade_offers(
    trade_id: int,
    player=Depends(current_player)
):
    with db() as con:
        trade = con.execute("""
            SELECT id, owner_id, status
            FROM trades
            WHERE id = %s
        """, (trade_id,)).fetchone()

        if not trade:
            raise HTTPException(404, "Listing not found.")

        if trade["owner_id"] != player["id"]:
            raise HTTPException(
                403,
                "Only the listing owner can view its offers."
            )

        rows = con.execute("""
            SELECT
                trade_offers.id,
                trade_offers.offered,
                trade_offers.status,
                trade_offers.created_at,
                players.username
            FROM trade_offers
            JOIN players ON players.id = trade_offers.player_id
            WHERE trade_offers.trade_id = %s
            ORDER BY trade_offers.created_at DESC
        """, (trade_id,)).fetchall()

    return {"offers": rows}


@app.post("/api/v1/trades/offers/accept")
def accept_trade_offer(
    data: TradeOfferAction,
    player=Depends(current_player)
):
    with db() as con:
        offer = con.execute("""
            SELECT
                trade_offers.id AS offer_id,
                trade_offers.trade_id,
                trade_offers.player_id,
                trade_offers.offered,
                trade_offers.status AS offer_status,
                trades.owner_id,
                trades.offered AS listed_transformer,
                trades.status AS trade_status
            FROM trade_offers
            JOIN trades ON trades.id = trade_offers.trade_id
            WHERE trade_offers.id = %s
            FOR UPDATE OF trades, trade_offers
        """, (data.offer_id,)).fetchone()

        if not offer:
            raise HTTPException(404, "Offer not found.")

        if offer["owner_id"] != player["id"]:
            raise HTTPException(
                403,
                "Only the listing owner can accept this offer."
            )

        if offer["trade_status"] != "Open":
            raise HTTPException(400, "This listing is no longer open.")

        if offer["offer_status"] != "Pending":
            raise HTTPException(400, "This offer is no longer pending.")

        owner_id = offer["owner_id"]
        offering_player_id = offer["player_id"]
        listed_transformer = offer["listed_transformer"]
        offered_transformer = offer["offered"]

        if not owns(con, owner_id, listed_transformer):
            raise HTTPException(
                400,
                "You no longer own the listed Transformer."
            )

        if not owns(con, offering_player_id, offered_transformer):
            raise HTTPException(
                400,
                "The player who made this offer no longer owns that Transformer."
            )

        if not remove_bot(con, owner_id, listed_transformer):
            raise HTTPException(400, "The listed Transformer is unavailable.")

        if not remove_bot(con, offering_player_id, offered_transformer):
            raise HTTPException(400, "The offered Transformer is unavailable.")

        add_bot(
            con,
            owner_id,
            offered_transformer,
            find_rarity(offered_transformer)
        )

        add_bot(
            con,
            offering_player_id,
            listed_transformer,
            find_rarity(listed_transformer)
        )

        con.execute("""
            UPDATE trades
            SET status = 'Completed'
            WHERE id = %s
        """, (offer["trade_id"],))

        con.execute("""
            UPDATE trade_offers
            SET status = CASE
                WHEN id = %s THEN 'Accepted'
                ELSE 'Declined'
            END
            WHERE trade_id = %s
              AND status = 'Pending'
        """, (data.offer_id, offer["trade_id"]))

    return {"message": "Trade completed! The Transformers have been swapped."}


@app.post("/api/v1/trades/offers/decline")
def decline_trade_offer(
    data: TradeOfferAction,
    player=Depends(current_player)
):
    with db() as con:
        offer = con.execute("""
            SELECT trade_offers.id, trade_offers.trade_id,
                   trades.owner_id, trade_offers.status
            FROM trade_offers
            JOIN trades ON trades.id = trade_offers.trade_id
            WHERE trade_offers.id = %s
            FOR UPDATE OF trades, trade_offers
        """, (data.offer_id,)).fetchone()

        if not offer:
            raise HTTPException(404, "Offer not found.")

        if offer["owner_id"] != player["id"]:
            raise HTTPException(
                403,
                "Only the listing owner can decline this offer."
            )

        if offer["status"] != "Pending":
            raise HTTPException(400, "This offer is no longer pending.")

        con.execute("""
            UPDATE trade_offers
            SET status = 'Declined'
            WHERE id = %s
        """, (data.offer_id,))

    return {"message": "Offer declined."}


@app.post("/api/v1/trades/cancel")
def cancel_trade(
    data: TradeAction,
    player=Depends(current_player)
):
    with db() as con:
        trade = con.execute("""
            SELECT id, status
            FROM trades
            WHERE id = %s AND owner_id = %s
            FOR UPDATE
        """, (data.trade_id, player["id"])).fetchone()

        if not trade or trade["status"] != "Open":
            raise HTTPException(404, "Your open listing wasn't found.")

        con.execute("""
            UPDATE trades
            SET status = 'Cancelled'
            WHERE id = %s
        """, (data.trade_id,))

        con.execute("""
            UPDATE trade_offers
            SET status = 'Declined'
            WHERE trade_id = %s AND status = 'Pending'
        """, (data.trade_id,))

    return {"message": "Your listing has been cancelled."}


# ==========================================
# LEADERBOARDS
# ==========================================

@app.get("/api/v1/leaderboards")
def leaderboards(player=Depends(current_player)):
    with db() as con:
        rows = con.execute("""
            SELECT players.username,
                   players.energon,
                   COALESCE(SUM(collection.quantity), 0) AS total_transformers
            FROM players
            LEFT JOIN collection ON collection.player_id = players.id
            GROUP BY players.id
            ORDER BY total_transformers DESC, players.energon DESC
            LIMIT 100
        """).fetchall()

    return {"leaderboard": rows}


# ==========================================
# SHOWCASES
# ==========================================

@app.post("/api/v1/showcases")
def set_showcase(
    data: ShowcaseRequest,
    player=Depends(current_player)
):
    with db() as con:
        if not owns(con, player["id"], data.transformer):
            raise HTTPException(400, "You don't own that Transformer.")

        con.execute("""
            UPDATE players SET showcase = %s
            WHERE id = %s
        """, (data.transformer, player["id"]))

    return {
        "message": "Showcase updated.",
        "transformer": data.transformer
    }


@app.get("/api/v1/showcases")
def get_showcases(player=Depends(current_player)):
    with db() as con:
        rows = con.execute("""
            SELECT username, showcase
            FROM players
            WHERE showcase IS NOT NULL
            ORDER BY username
        """).fetchall()

    return {"showcases": rows}


# ==========================================
# WEBSITE HOMEPAGE
# ==========================================

@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(WEB_PAGE)


@app.get("/health")
def health():
    with db() as con:
        con.execute("SELECT 1")

    return {"status": "healthy"}
