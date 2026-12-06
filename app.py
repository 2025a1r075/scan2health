import json
from google.genai import types
from flask import Flask, render_template_string, request, jsonify
import requests
from dotenv import load_dotenv
from google import genai
import os

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

app = Flask(__name__)
@app.route("/api/chat", methods=["POST"])
def chat():
    try:
        data = request.get_json()
        question = data.get("message", "").strip()

        if not question:
            return jsonify({"reply": "Please enter a question."})

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
           contents=(
    "You are Scan2Health AI, a friendly and professional nutrition assistant. "
    "Answer food, nutrition, calories, protein, sugar and healthy eating questions "
    "in simple language. "
    "Make every answer attractive and easy to read. "
    "Use a short heading when appropriate. "
    "Use **bold** for important nutrition terms. "
    "Use bullet points for lists and separate paragraphs for different ideas. "
    "Keep answers clear and avoid unnecessarily long explanations. "
    "Do not diagnose diseases or replace professional medical advice. "
    "Question: " + question
)
        )

        return jsonify({"reply": response.text})

    except Exception as e:
        print("Gemini error:", e)
        return jsonify({
            "reply": "Sorry, I could not answer right now. Please try again."
        }), 500
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

OFF_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"
OFF_PRODUCT_URL = "https://world.openfoodfacts.org/api/v2/product/"
OFF_HEADERS = {"User-Agent": "Scan2HealthAI/2.0 (educational college project)"}

# Demo values are per 100 g. They are examples, not actual branded product data.
DEMO_PRODUCTS = {
    "chips": {
        "name": "Potato Chips", "brand": "Sample product",
        "sugar": 2, "sodium": 650, "protein": 6, "fiber": 3, "fat": 18,
        "ingredients": "Potatoes, vegetable oil, salt, seasoning",
        "alternative": "Roasted chickpeas", "alternative_key": "chickpeas"
    },
    "noodles": {
        "name": "Instant Noodles", "brand": "Sample product",
        "sugar": 4, "sodium": 1200, "protein": 8, "fiber": 2, "fat": 14,
        "ingredients": "Wheat flour, vegetable oil, salt, spices",
        "alternative": "Whole-grain noodles with vegetables",
        "alternative_key": "chickpeas"
    },
    "cereal": {
        "name": "Chocolate Cereal", "brand": "Sample product",
        "sugar": 25, "sodium": 180, "protein": 7, "fiber": 5, "fat": 4,
        "ingredients": "Whole grains, cocoa, sugar",
        "alternative": "Lower-sugar whole-grain cereal",
        "alternative_key": "chickpeas"
    },
    "chickpeas": {
        "name": "Roasted Chickpeas", "brand": "Sample product",
        "sugar": 2, "sodium": 120, "protein": 19, "fiber": 12, "fat": 6,
        "ingredients": "Roasted chickpeas, spices",
        "alternative": "Potato chips", "alternative_key": "chips"
    }
}
GOALS = ["Fitness / Muscle Gain", "Weight Management", "Lower Sugar", "General Wellness"]


def number_or_none(value):
    """Convert nutrition data to a finite float; missing/invalid values stay None."""
    try:
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            return None
        return result
    except (TypeError, ValueError):
        return None


def analyze_food(food, goal):
    """Transparent educational heuristic, not a medical or regulatory score."""
    score = 100
    alerts = []
    tips = []

    sugar = number_or_none(food.get("sugar"))
    sodium = number_or_none(food.get("sodium"))
    protein = number_or_none(food.get("protein"))
    fiber = number_or_none(food.get("fiber"))
    fat = number_or_none(food.get("fat"))

    # Do not penalize missing values as if they were zero.
    if sugar is not None:
        if sugar > 22.5:
            score -= 20
            alerts.append("High sugar per 100 g")
        elif sugar > 10:
            score -= 10
            alerts.append("Moderate-to-high sugar per 100 g")
    else:
        tips.append("Sugar information is not available.")

    if sodium is not None:
        if sodium > 600:
            score -= 20
            alerts.append("High sodium per 100 g")
        elif sodium > 300:
            score -= 10
            alerts.append("Moderate-to-high sodium per 100 g")
    else:
        tips.append("Sodium information is not available.")

    if fat is not None and fat > 17.5:
        score -= 10
        alerts.append("High total fat per 100 g")

    if fiber is not None and fiber < 3:
        score -= 10
        alerts.append("Low fibre per 100 g")

    if goal == "Fitness / Muscle Gain":
        if protein is not None and protein < 10:
            score -= 10
            tips.append("This product is not particularly protein-rich; pair it with a protein source.")
        elif protein is None:
            tips.append("Protein information is missing, so fitness suitability cannot be judged.")
        else:
            tips.append("It provides some protein; check the serving size for your overall daily intake.")

    elif goal == "Weight Management":
        tips.append("Compare the serving size and energy per serving; portion size matters.")

    elif goal == "Lower Sugar":
        if sugar is not None and sugar > 10:
            score -= 10
            alerts.append("This may not fit a lower-sugar preference.")

    elif goal == "General Wellness":
        tips.append("For everyday choices, compare fibre, sodium, sugar and the ingredient list.")

    score = max(0, min(100, score))
    label = "Better fit" if score >= 75 else "Check the label" if score >= 50 else "Limit / compare"
    if not alerts:
        alerts.append("No major flags from the available values; this does not mean the food is automatically healthy.")
    return score, label, alerts, tips


def product_from_off(item):
    n = item.get("nutriments") or {}
    return {
        "name": item.get("product_name") or "Name unavailable",
        "brand": item.get("brands") or "Brand unavailable",
        "image": item.get("image_front_small_url") or item.get("image_url") or "",
        "code": item.get("code") or "",
        "sugar": number_or_none(n.get("sugars_100g")),
        "sodium": number_or_none(n.get("sodium_100g")),
        "protein": number_or_none(n.get("proteins_100g")),
        "fiber": number_or_none(n.get("fiber_100g")),
        "fat": number_or_none(n.get("fat_100g")),
        "energy": number_or_none(n.get("energy-kcal_100g")),
        "ingredients": item.get("ingredients_text") or "Ingredients not listed in the database",
        "quantity": item.get("quantity") or "Not listed",
        "source": "Open Food Facts"
    }


def fetch_off_product(barcode):
    response = requests.get(
        OFF_PRODUCT_URL + requests.utils.quote(barcode) + ".json",
        headers=OFF_HEADERS,
        timeout=15
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") != 1:
        return None
    return product_from_off(payload.get("product") or {})


BASE_STYLE = """
:root{--green:#147a4b;--deep:#103c2b;--mint:#e9f6ee;--ink:#183b2b;--muted:#6b8174;--line:#e4eee7}
*{box-sizing:border-box}body{margin:0;font-family:Inter,Segoe UI,Arial,sans-serif;background:#f5f8f5;color:var(--ink)}
header{background:linear-gradient(115deg,#103c2b,#16834f);color:white;padding:18px clamp(18px,5vw,70px);display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.logo{font-size:24px;font-weight:800;letter-spacing:-.5px}header a{color:#e7fff0;text-decoration:none;margin-left:16px;font-size:14px}
main{max-width:1120px;margin:36px auto;padding:0 20px}.hero{padding:25px 0 30px}.eyebrow{color:var(--green);font-weight:700;font-size:13px;letter-spacing:1.3px;text-transform:uppercase}
h1{font-size:clamp(30px,4vw,44px);line-height:1.12;margin:12px 0;color:var(--deep);letter-spacing:-1px}h2{margin:0 0 16px;font-size:22px}h3{margin:10px 0}
p{line-height:1.65}.muted{color:var(--muted);font-size:14px}.grid{display:grid;grid-template-columns:minmax(280px,.85fr) minmax(0,1.15fr);gap:22px;align-items:start}
.card{background:white;border:1px solid var(--line);border-radius:18px;padding:26px;box-shadow:0 10px 30px #183b2b0a;margin-bottom:22px}
label{display:block;font-weight:700;margin:16px 0 8px}input,select{width:100%;padding:13px 14px;border:1px solid #cfdfd4;border-radius:10px;background:white;font:inherit;color:var(--ink)}input:focus,select:focus{outline:3px solid #16834f22;border-color:var(--green)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:0;border-radius:10px;background:var(--green);color:white;padding:13px 18px;font-weight:700;font-size:15px;text-decoration:none;cursor:pointer;margin-top:16px}.btn:hover{background:#10643e}.btn.secondary{background:#e7f5ec;color:var(--green)}.btn.full{width:100%}
.quick{display:flex;flex-wrap:wrap;gap:10px;margin-top:18px}.pill{display:inline-block;background:var(--mint);color:var(--green);border-radius:999px;padding:8px 13px;font-size:13px;font-weight:700}
.scoreline{display:flex;align-items:center;gap:18px;flex-wrap:wrap}.score{font-size:48px;font-weight:800;color:var(--green);letter-spacing:-2px}.statgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:18px 0}.stat{padding:14px;background:#f7faf7;border:1px solid var(--line);border-radius:12px}.stat small{display:block;color:var(--muted);margin-bottom:6px}.stat strong{font-size:20px}
.alert{padding:12px 14px;background:#fff5e6;color:#80551c;border-radius:10px;margin:8px 0;font-size:14px}.tip{padding:12px 14px;background:#eef7f0;color:#315c43;border-radius:10px;margin:8px 0;font-size:14px}
.product{display:grid;grid-template-columns:90px 1fr;gap:16px;align-items:start}.product img{width:90px;height:100px;object-fit:contain;background:#f7faf7;border-radius:10px}.product h3{margin-top:0}.bar{height:9px;background:#e8efe9;border-radius:99px;overflow:hidden;margin:10px 0 18px}.bar span{display:block;height:100%;background:linear-gradient(90deg,#39b879,#147a4b);border-radius:99px}
.notice{font-size:12px;color:#738477;line-height:1.6;border-top:1px solid var(--line);padding-top:14px;margin-top:18px}
footer{text-align:center;padding:30px 20px;background:var(--deep);color:#d9efe2;margin-top:45px;font-size:14px}
.results{display:grid;gap:14px}.resultcard{background:white;border:1px solid var(--line);border-radius:15px;padding:18px}.resultcard form{display:inline}
@media(max-width:780px){.grid{grid-template-columns:1fr}main{margin:20px auto}.card{padding:20px}header{align-items:flex-start}header nav{display:flex;flex-wrap:wrap;gap:8px}header a{margin:0 10px 0 0}}
"""

HOME_TEMPLATE = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scan2Health AI | Scan · Analyze · Choose Healthy</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>{{ style|safe }}
:root{--green:#07883e;--deep:#064b2b;--lime:#d9f8a7;--leaf:#31a94b;--dark:#092f20;--soft:#f5fff0}
body{font-family:Inter,Segoe UI,Arial,sans-serif;background:#f7fbf4;color:#0b1c17;overflow-x:hidden}
.site-header{height:96px;background:#fff;display:flex;align-items:center;justify-content:space-between;padding:12px clamp(18px,3vw,48px);gap:22px;border-bottom:1px solid #e7eee5;position:relative;z-index:2}
.brand{display:flex;align-items:center;gap:14px;min-width:285px}.brand-mark{width:62px;height:62px;border-radius:20px;background:linear-gradient(145deg,#b5ed7a,#079247);display:grid;place-items:center;color:white;font-size:38px;box-shadow:0 8px 18px #0a8b3c22}.brand-name{font-size:clamp(22px,2.6vw,38px);font-weight:900;letter-spacing:-1.5px;color:#064b2b;line-height:1}.brand-tag{font-size:14px;color:#2d3d35;margin-top:7px;text-align:center;letter-spacing:.1px}
.main-nav{display:flex;align-items:center;justify-content:center;gap:8px;flex-wrap:wrap}.main-nav a{display:inline-flex;align-items:center;gap:9px;padding:15px 19px;border-radius:30px;text-decoration:none;color:#101a16;font-weight:650;font-size:15px;white-space:nowrap}.main-nav a.active,.main-nav a.nav-cta{background:linear-gradient(135deg,#079448,#006b32);color:#fff;box-shadow:0 7px 16px #07883e20}.main-nav a:hover{background:#eaf8ed;color:#08763b}.main-nav a.active:hover,.main-nav a.nav-cta:hover{color:white;background:#006b32}
.hero-band{background:linear-gradient(110deg,#fafff4 0%,#edffd7 44%,#d4f6a6 100%);position:relative;overflow:hidden;min-height:430px;border-bottom:1px solid #d6edc8}.hero-band:before{content:"";position:absolute;width:650px;height:250px;border-radius:50%;background:#c2ee8a66;right:-100px;top:-80px;transform:rotate(-18deg)}.hero-band:after{content:"";position:absolute;left:-4%;bottom:-120px;width:70%;height:200px;border-radius:50%;background:#b9e98d55;transform:rotate(-7deg)}
.hero-layout{position:relative;z-index:1;max-width:1500px;margin:auto;padding:38px clamp(24px,4vw,68px) 34px;display:grid;grid-template-columns:1.1fr .95fr .8fr;gap:30px;align-items:center;min-height:430px}.hero-copy h1{font-size:clamp(36px,4.1vw,62px);line-height:1.04;letter-spacing:-2.4px;margin:0 0 18px;font-weight:900;color:#101b21}.hero-copy h1 span{color:#07883e;display:block}.hero-copy p{font-size:clamp(16px,1.45vw,21px);line-height:1.45;font-weight:500;max-width:540px;margin:0;color:#14211b}.hero-swoosh{width:210px;height:20px;border-top:5px solid #07883e;border-radius:50%;transform:rotate(-4deg);margin:17px 0 0 70px}
.upload-panel{background:#ffffffed;border:1px solid #d7e9d2;border-radius:28px;padding:22px;box-shadow:0 18px 45px #254c2c18;backdrop-filter:blur(5px)}.upload-panel h2{display:flex;align-items:center;gap:12px;font-size:20px;letter-spacing:-.5px;margin:0 0 17px;color:#15221b}.camera-icon{width:38px;height:38px;border-radius:12px;background:#e3f7e5;display:grid;place-items:center;font-size:22px}.upload-drop{border:2px dashed #a9b9af;border-radius:17px;background:#fbfdfb;padding:20px 14px;text-align:center;display:block;cursor:pointer;transition:.2s}.upload-drop:hover{border-color:#07883e;background:#f2fff4}.upload-drop .upload-symbol{font-size:42px;color:#07883e;display:block;margin-bottom:8px}.upload-drop strong{display:block;font-size:17px;line-height:1.35}.upload-drop small{display:block;color:#65756b;margin-top:5px}.or-row{display:flex;align-items:center;justify-content:center;gap:14px;color:#607267;font-weight:700;margin:11px 0}.or-row:before,.or-row:after{content:"";height:1px;width:36px;background:#c8d5ca}.hero-button{display:flex;align-items:center;justify-content:center;gap:10px;width:100%;border:0;border-radius:16px;padding:15px 18px;background:linear-gradient(120deg,#079849,#006c33);color:#fff;font-weight:800;font-size:19px;text-decoration:none;cursor:pointer;box-shadow:0 8px 20px #07883e25}.hero-button:hover{filter:brightness(.96);transform:translateY(-1px)}.selected-file{font-size:12px;color:#477454;margin-top:8px;min-height:16px;overflow-wrap:anywhere}
.label-art{position:relative;min-height:320px;display:flex;align-items:center;justify-content:center}.nutrition-paper{width:230px;max-width:100%;background:#fff;border:8px solid white;box-shadow:0 14px 26px #284a2633;transform:rotate(6deg);padding:8px;color:#111;font-family:Arial,sans-serif;position:relative;z-index:1}.nutrition-paper h3{font-size:20px;margin:0;border-bottom:5px solid #111;padding-bottom:5px}.nutrition-paper .per{background:#087c36;color:#fff;font-weight:700;padding:5px 7px;margin:4px 0}.nutrition-paper .nf-row{display:flex;justify-content:space-between;border-bottom:1px solid #b8b8b8;padding:5px 2px;font-size:13px;font-weight:600}.nutrition-paper .nf-row b{font-weight:800}.know-note{position:absolute;right:-5px;top:65px;color:#126c31;font-family:cursive;font-weight:700;font-style:italic;font-size:clamp(22px,2vw,32px);transform:rotate(-9deg);line-height:1.2;text-align:center}.know-note:after{content:"";display:block;width:100px;border-bottom:4px solid #087d38;border-radius:50%;margin:10px auto 0;transform:rotate(-8deg)}.fruit-decor{position:absolute;bottom:0;right:-15px;font-size:66px;filter:drop-shadow(0 10px 9px #254a2222)}.score-bubble{position:absolute;bottom:0;left:2px;z-index:2;background:#fff;border:5px solid #fff;border-radius:30px;padding:9px 15px;display:flex;align-items:center;gap:10px;box-shadow:0 7px 20px #183b2b22;font-size:14px;font-weight:800;color:#08763b}.score-check{width:40px;height:40px;border-radius:50%;background:#0a9a47;color:white;display:grid;place-items:center;font-size:26px}
.feature-section{max-width:1500px;margin:0 auto;padding:20px clamp(18px,2vw,30px) 14px;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:22px}.feature-card{background:#fff;border:1px solid #e4eae4;border-radius:26px;min-height:218px;padding:18px 20px 16px;text-align:center;box-shadow:0 9px 24px #173b2410;display:flex;flex-direction:column;align-items:center}.feature-icon{width:68px;height:68px;border-radius:50%;display:grid;place-items:center;font-size:35px;margin-bottom:7px}.feature-card h3{font-size:20px;letter-spacing:-.6px;margin:0 0 8px;color:#101b21}.feature-card p{font-size:15px;line-height:1.35;margin:0 0 12px;color:#27342d;max-width:230px}.feature-link{margin-top:auto;display:inline-flex;align-items:center;justify-content:center;gap:8px;border:2px solid #18813e;color:#126b31;border-radius:30px;padding:9px 22px;text-decoration:none;font-weight:700;font-size:14px;min-width:170px}.feature-link:hover{background:#eaf8ec}.icon-search{background:#d8f9d2;color:#087b38}.icon-camera{background:#d3efff;color:#0874b9}.icon-ai{background:#e8d8ff;color:#5c27a4}.icon-leaf{background:#ffebbf;color:#ba6509}.goal-strip{max-width:1500px;margin:5px auto 20px;padding:14px clamp(18px,2vw,30px);background:linear-gradient(100deg,#f2ffbd,#e2f9c9);border:1px solid #d3efb2;border-radius:25px;display:flex;align-items:center;gap:20px;flex-wrap:wrap}.goal-intro{display:flex;align-items:center;gap:13px;margin-right:auto}.goal-trophy{font-size:40px}.goal-intro strong{display:block;font-size:21px;color:#101b21}.goal-intro small{font-size:14px;color:#263a2d}.goal-options{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.goal-chip{display:inline-flex;align-items:center;gap:8px;background:#fff;border:1px solid #cde8c7;border-radius:30px;padding:12px 18px;color:#15231b;font-weight:650;text-decoration:none;box-shadow:0 4px 10px #1c4b2610;white-space:nowrap}.goal-chip:hover{border-color:#07883e;background:#f8fff7}.goal-go{display:inline-flex;align-items:center;gap:12px;background:linear-gradient(120deg,#079849,#006c33);color:white;text-decoration:none;border-radius:30px;padding:15px 24px;font-weight:800;font-size:17px;white-space:nowrap;margin-left:auto}.goal-go:hover{background:#006c33}
.site-footer{background:linear-gradient(110deg,#07532d,#003c23);color:#effff0;position:relative;overflow:hidden;padding:26px clamp(20px,4vw,65px);display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap}.site-footer:before{content:"";position:absolute;left:-3%;top:-65px;width:106%;height:100px;background:#0c7c3a;border-radius:50%}.footer-brand,.footer-motto,.footer-right{position:relative;z-index:1}.footer-brand{font-weight:800;font-size:18px}.footer-motto{font-family:cursive;font-style:italic;font-size:clamp(20px,2.5vw,35px);text-align:center}.footer-right{font-size:13px;text-align:right}.footer-right span{font-size:24px;margin-left:8px}
@media(max-width:1100px){.site-header{height:auto;flex-wrap:wrap}.brand{min-width:0}.main-nav{width:100%;justify-content:flex-start}.hero-layout{grid-template-columns:1fr 1fr}.label-art{display:none}.feature-section{grid-template-columns:repeat(2,minmax(0,1fr))}.goal-strip{align-items:flex-start}.goal-options{order:3;width:100%}.goal-go{margin-left:0}}
@media(max-width:680px){.site-header{padding:14px 18px}.brand-mark{width:48px;height:48px;font-size:30px}.brand-name{font-size:24px}.brand-tag{font-size:11px}.main-nav{gap:2px}.main-nav a{padding:10px 12px;font-size:13px}.hero-layout{grid-template-columns:1fr;padding:28px 18px;gap:24px}.hero-copy h1{font-size:39px;letter-spacing:-1.5px}.upload-panel{padding:18px;border-radius:22px}.feature-section{grid-template-columns:1fr;gap:14px;padding:14px}.feature-card{min-height:190px}.goal-strip{margin:8px 12px 16px;border-radius:20px;padding:16px}.goal-options{gap:8px}.goal-chip{padding:10px 13px;font-size:13px}.goal-go{width:100%;justify-content:center}.site-footer{justify-content:center;text-align:center}.footer-right{text-align:center}}

/* SCAN2HEALTH AI - PREMIUM CHATBOT */

.chat-launcher {
    position: fixed;
    right: 26px;
    bottom: 25px;
    width: 68px;
    height: 68px;
    border: 3px solid white;
    border-radius: 50%;
    background: linear-gradient(135deg, #16ad59, #006b32);
    color: white;
    font-size: 30px;
    cursor: pointer;
    box-shadow: 0 8px 25px #07883e55;
    z-index: 9999;
    animation: chatFloat 3s ease-in-out infinite;
    transition: transform .25s, box-shadow .25s;
}

.chat-launcher:hover {
    transform: scale(1.12);
    box-shadow: 0 12px 30px #07883e77;
}

@keyframes chatFloat {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-8px); }
}

.chat-panel {
    display: none;
    position: fixed;
    right: 26px;
    bottom: 108px;
    width: 390px;
    max-width: calc(100vw - 28px);
    height: min(590px, calc(100vh - 135px));
    background: #fff;
    border: 1px solid #dcebdd;
    border-radius: 25px;
    box-shadow: 0 18px 60px #092f2030;
    overflow: hidden;
    z-index: 9999;
    transform-origin: bottom right;
}

.chat-panel.chat-open {
    display: flex;
    flex-direction: column;
    animation: chatAppear .3s ease-out;
}

@keyframes chatAppear {
    from { opacity: 0; transform: translateY(18px) scale(.94); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}

.chat-heading {
    flex-shrink: 0;
    background: linear-gradient(120deg, #079849, #005b2d);
    color: white;
    padding: 17px 18px;
    display: flex;
    align-items: center;
    gap: 12px;
}

.chat-avatar {
    width: 45px;
    height: 45px;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    border-radius: 15px;
    background: #ffffff25;
    border: 1px solid #ffffff55;
    font-size: 25px;
}

.chat-heading-text {
    flex: 1;
    min-width: 0;
}

.chat-heading-text strong {
    display: block;
    font-size: 16px;
    letter-spacing: -.3px;
}

.chat-heading-text small {
    display: block;
    margin-top: 5px;
    font-size: 11px;
    color: #e0ffe9;
}

.chat-online-dot {
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #9cff80;
    margin-right: 5px;
    box-shadow: 0 0 8px #9cff80;
}

.chat-close {
    border: 0;
    background: #ffffff20;
    color: white;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    font-size: 18px;
    cursor: pointer;
    transition: background .2s, transform .2s;
}

.chat-close:hover {
    background: #ffffff40;
    transform: rotate(90deg);
}

.chat-messages {
    flex: 1;
    min-height: 0;
    padding: 17px 14px;
    overflow-y: auto;
    background:
        radial-gradient(circle at 10% 10%, #e9f8e9 0, transparent 30%),
        #f8fbf8;
    scroll-behavior: smooth;
}

.chat-welcome {
    text-align: center;
    color: #60766a;
    font-size: 11px;
    margin: 2px 0 15px;
}

.chat-bubble {
    position: relative;
    padding: 12px 15px;
    margin: 10px 0;
    border-radius: 17px;
    max-width: 90%;
    font-size: 13px;
    line-height: 1.65;
    overflow-wrap: anywhere;
    animation: messageAppear .25s ease-out;
}

@keyframes messageAppear {
    from { opacity: 0; transform: translateY(9px); }
    to { opacity: 1; transform: translateY(0); }
}

.chat-bot {
    background: white;
    color: #243b2d;
    border: 1px solid #e1eee2;
    border-bottom-left-radius: 5px;
    margin-right: auto;
    box-shadow: 0 3px 12px #183b2b0b;
}

.chat-user {
    background: linear-gradient(135deg, #078f45, #08733a);
    color: white;
    margin-left: auto;
    border-bottom-right-radius: 5px;
    box-shadow: 0 4px 12px #07883e22;
}

.chat-bubble p {
    margin: 0 0 9px;
    line-height: 1.65;
}

.chat-bubble p:last-child {
    margin-bottom: 0;
}

.chat-bubble h3 {
    color: #08763b;
    font-size: 14px;
    margin: 12px 0 6px;
}

.chat-bubble ul {
    padding-left: 20px;
    margin: 6px 0 10px;
}

.chat-bubble li {
    margin: 4px 0;
}

.chat-bubble strong {
    color: #075c30;
    font-weight: 800;
}

.chat-user strong {
    color: white;
}

.chat-bot-label {
    display: block;
    color: #07883e;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: .7px;
    margin-bottom: 6px;
    text-transform: uppercase;
}

.chat-typing {
    display: flex;
    align-items: center;
    gap: 5px;
    min-height: 22px;
}

.chat-typing span {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #07883e;
    animation: typingBounce .8s infinite ease-in-out;
}

.chat-typing span:nth-child(2) { animation-delay: .15s; }
.chat-typing span:nth-child(3) { animation-delay: .3s; }

@keyframes typingBounce {
    0%, 60%, 100% { transform: translateY(0); opacity: .5; }
    30% { transform: translateY(-6px); opacity: 1; }
}

.chat-input-area {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 13px;
    background: white;
    border-top: 1px solid #e5eee6;
}

.chat-input-area input {
    flex: 1;
    min-width: 0;
    padding: 13px 16px;
    border: 1px solid #d7e5d9;
    border-radius: 25px;
    background: #f8fbf8;
    font: inherit;
    font-size: 13px;
    outline: none;
}

.chat-input-area input:focus {
    border-color: #07883e;
    box-shadow: 0 0 0 3px #07883e15;
}

.chat-input-area button {
    flex-shrink: 0;
    border: 0;
    border-radius: 50%;
    width: 45px;
    height: 45px;
    background: linear-gradient(135deg, #079849, #006b32);
    color: white;
    font-size: 20px;
    cursor: pointer;
    transition: transform .2s, opacity .2s;
}

.chat-input-area button:hover {
    transform: scale(1.08);
}

.chat-input-area button:disabled {
    opacity: .5;
    cursor: not-allowed;
}

@media(max-width:450px) {
    .chat-panel {
        right: 10px;
        bottom: 88px;
        width: calc(100vw - 20px);
        height: min(590px, calc(100vh - 110px));
    }

    .chat-launcher {
        right: 17px;
        bottom: 17px;
    }
}

/* =================================
   SCAN2HEALTH AI - PREMIUM ANIMATIONS
================================= */

/* Hero heading entrance */
.hero-copy {
    animation: slideFromLeft 1s cubic-bezier(.2,.8,.2,1) both;
}

@keyframes slideFromLeft {
    from {
        opacity: 0;
        transform: translateX(-55px);
    }
    to {
        opacity: 1;
        transform: translateX(0);
    }
}

/* Upload panel floating animation */
.upload-panel {
    animation: panelFloat 5s ease-in-out infinite;
    box-shadow: 0 18px 45px #07883e20;
    transition: box-shadow .4s;
}

.upload-panel:hover {
    box-shadow: 0 20px 55px #07883e45;
}


@keyframes panelFloat {
    0%, 100% { transform: translateY(0); }
    50% { transform: translateY(-9px); }
}

/* Nutrition facts card */
.nutrition-paper {
    animation: paperFloat 5s ease-in-out infinite;
    transform-origin: center;
}

@keyframes paperFloat {
    0%, 100% {
        transform: translateY(0) rotate(6deg);
    }
    50% {
        transform: translateY(-13px) rotate(3deg);
    }
}

/* Floating fruits */
.fruit-decor {
    animation: fruitBounce 3.5s ease-in-out infinite;
}

@keyframes fruitBounce {
    0%, 100% {
        transform: translateY(0) rotate(-3deg);
    }
    50% {
        transform: translateY(-17px) rotate(5deg);
    }
}

/* Extra floating fruit decorations */
.hero-layout::before {
    content: "🍏";
    position: absolute;
    top: 22px;
    left: 47%;
    font-size: 35px;
    animation: fruitBounce 4s ease-in-out infinite;
    pointer-events: none;
}

.hero-layout::after {
    content: "🌿";
    position: absolute;
    bottom: 20px;
    right: 32%;
    font-size: 38px;
    animation: fruitBounce 5s ease-in-out infinite reverse;
    pointer-events: none;
}

/* Health score pulse */
.score-bubble {
    animation: scorePulse 2.5s ease-in-out infinite;
}

@keyframes scorePulse {
    0%, 100% {
        box-shadow: 0 7px 20px #183b2b22;
    }
    50% {
        box-shadow: 0 8px 30px #07883e55;
    }
}

/* Animated upload border */
.upload-drop {
    background: linear-gradient(
        120deg,
        #ffffff,
        #eaffed,
        #ffffff
    );
    background-size: 200% 200%;
    animation: uploadGlow 4s ease infinite;
}

@keyframes uploadGlow {
    0%, 100% { background-position: 0% 50%; }
    50% { background-position: 100% 50%; }
}

/* Analyze button */
.hero-button {
    position: relative;
    overflow: hidden;
    transition: transform .3s, box-shadow .3s;
}

.hero-button:hover {
    transform: translateY(-4px) scale(1.02);
    box-shadow: 0 10px 25px #07883e55;
}

.hero-button::after {
    content: "";
    position: absolute;
    top: 0;
    left: -120%;
    width: 60%;
    height: 100%;
    background: linear-gradient(
        90deg,
        transparent,
        #ffffff70,
        transparent
    );
    transform: skewX(-20deg);
}

.hero-button:hover::after {
    animation: buttonShine .8s ease;
}

@keyframes buttonShine {
    to { left: 150%; }
}

/* Feature card entrance and hover */
.feature-card {
    animation: cardEntrance .8s ease backwards;
    transition: transform .35s, box-shadow .35s;
}

.feature-card:nth-child(1) { animation-delay: .15s; }
.feature-card:nth-child(2) { animation-delay: .3s; }
.feature-card:nth-child(3) { animation-delay: .45s; }
.feature-card:nth-child(4) { animation-delay: .6s; }

@keyframes cardEntrance {
    from {
        opacity: 0;
        transform: translateY(35px);
    }
    to {
        opacity: 1;
        transform: translateY(0);
    }
}

.feature-card:hover {
    transform: translateY(-10px);
    box-shadow: 0 18px 35px #07883e20;
}

/* Navigation hover */
.main-nav a {
    transition: all .3s ease;
}

.main-nav a:hover {
    transform: translateY(-3px);
}

/* Background movement */
.hero-band::before {
    animation: backgroundFloat 9s ease-in-out infinite;
}

@keyframes backgroundFloat {
    0%, 100% { transform: rotate(-18deg) translateY(0); }
    50% { transform: rotate(-12deg) translateY(20px); }
}

/* Accessibility: respect reduced motion */
@media (prefers-reduced-motion: reduce) {
    .hero-copy,
    .upload-panel,
    .nutrition-paper,
    .fruit-decor,
    .score-bubble,
    .feature-card,
    .hero-layout::before,
    .hero-layout::after,
    .hero-band::before,
    .upload-drop {
        animation: none !important;
    }

    * {
        scroll-behavior: auto !important;
        transition-duration: .01ms !important;
    }
}

.reveal-on-scroll {
    opacity: 0;
    transform: translateY(35px);
    transition: opacity .8s ease, transform .8s ease;
}

.reveal-on-scroll.is-visible {
    opacity: 1;
    transform: translateY(0);
}

</style></head><body>
<header class="site-header"><a class="brand" href="/" style="text-decoration:none"><div class="brand-mark">♥</div><div><div class="brand-name">Scan2Health AI</div><div class="brand-tag">Scan · Analyze · Choose Healthy</div></div></a>
<nav class="main-nav"><a class="active" href="/">⌂ Home</a><a href="/search">⌕ Search Food</a><a href="/label">▣ Scan Nutrition</a><a href="#about">ⓘ About</a><a class="nav-cta" href="/label">♥ Healthy Living</a></nav></header>
<section class="hero-band"><div class="hero-layout"><div class="hero-copy"><h1>Make Healthier<br>Food Choices with <span>Scan2Health AI</span></h1><p>Upload a product’s nutrition label, and get instant nutrition analysis, personalized recommendations and healthier alternatives!</p><div class="hero-swoosh"></div></div>
<div class="upload-panel"><h2><span class="camera-icon">📷</span> Analyze Nutrition Information</h2><a class="upload-drop" href="/label"><span class="upload-symbol">▧</span><strong>Upload a photo of the<br>nutrition label</strong><small>(e.g. product backside)</small><span class="hero-button" style="width:auto;max-width:190px;margin:12px auto 0;padding:10px 14px;font-size:15px">▰ Choose Image</span></a><div class="or-row">OR</div><a class="hero-button" href="/label">✨ Analyze My Food</a></div>
<div class="label-art"><div class="nutrition-paper"><h3>Nutrition Facts</h3><div class="per">Per 100 g</div><div class="nf-row"><span>Energy</span><b>527 kcal</b></div><div class="nf-row"><span>Protein</span><b>6.3 g</b></div><div class="nf-row"><span>Carbohydrate</span><b>57.1 g</b></div><div class="nf-row"><span>– Sugars</span><b>24.5 g</b></div><div class="nf-row"><span>Fat</span><b>29.8 g</b></div><div class="nf-row"><span>– Saturates</span><b>0.6 g</b></div><div class="nf-row"><span>Sodium</span><b>0.6 g</b></div><div class="nf-row"><span>Fibre</span><b>3.1 g</b></div></div><div class="know-note">Know<br>What You Eat!</div><div class="fruit-decor">🍎🍅</div><div class="score-bubble"><span class="score-check">✓</span><span>Get Instant<br>Health Score!</span></div></div></div></section>
<section class="feature-section"><article class="feature-card"><div class="feature-icon icon-search">⌕</div><h3>Search Food Products</h3><p>Find real food products<br>from our database.</p><a class="feature-link" href="/search">Search Now →</a></article>
<article class="feature-card"><div class="feature-icon icon-camera">📷</div><h3>Scan Nutrition Label</h3><p>Upload a photo of nutrition<br>information.</p><a class="feature-link" href="/label">Try Scan →</a></article>
<article class="feature-card"><div class="feature-icon icon-ai">♧</div><h3>AI Health Analysis</h3><p>Get smart insights<br>based on nutrition values.</p><a class="feature-link" href="/label">Learn More →</a></article>
<article class="feature-card"><div class="feature-icon icon-leaf">🍃</div><h3>Healthy Alternatives</h3><p>Discover better food<br>choices for your goals.</p><a class="feature-link" href="/search">Explore →</a></article></section>
<section class="goal-strip"><div class="goal-intro"><span class="goal-trophy">🏆</span><div><strong>Your Health Goals</strong><small>Choose what matters most:</small></div></div><div class="goal-options"><a class="goal-chip" href="/label">🏋️ Fitness</a><a class="goal-chip" href="/label">🩸 Low Sugar</a><a class="goal-chip" href="/label">⚖️ Weight Management</a><a class="goal-chip" href="/label">❤️ General Wellness</a></div><a class="goal-go" href="/label">Get Started →</a></section>
<footer class="site-footer" id="about"><div class="footer-brand">🌿 Scan2Health AI</div><div class="footer-motto">Small Choices. Big Difference.</div><div class="footer-right">Eat Smart · Live Healthy · Be Happy <span>♡</span></div></footer>

<!-- SCAN2HEALTH AI CHATBOT -->

<button class="chat-launcher"
        onclick="toggleNutritionChat()"
        aria-label="Open nutrition chatbot">
    💬
</button>

<div class="chat-panel" id="nutritionChat">

    <div class="chat-heading">
        <div class="chat-avatar">🌿</div>

        <div class="chat-heading-text">
            <strong>Scan2Health AI</strong>
            <small>
                <span class="chat-online-dot"></span>
                Your Personal Nutrition Assistant
            </small>
        </div>

        <button class="chat-close"
                onclick="toggleNutritionChat()"
                aria-label="Close chatbot">✕</button>
    </div>

    <div class="chat-messages" id="chatMessages">

        <div class="chat-welcome">
            ✨ YOUR HEALTHY LIVING COMPANION
        </div>

        <div class="chat-bubble chat-bot">
            <span class="chat-bot-label">🌿 Scan2Health AI</span>
            <p>Hello! Welcome to Scan2Health AI! 👋</p>
            <p>I'm your personal nutrition assistant. I can help you with:</p>
            <ul>
                <li>🥗 Healthy and unhealthy food choices</li>
                <li>💪 Protein, calories and nutrition</li>
                <li>🍬 Sugar and sodium information</li>
                <li>❤️ Everyday healthy eating tips</li>
            </ul>
            <p>What would you like to know today?</p>
        </div>

    </div>

    <form class="chat-input-area"
          onsubmit="sendNutritionMessage(event)">

        <input id="chatInput"
               type="text"
               placeholder="Ask anything about nutrition..."
               autocomplete="off"
               required>

        <button id="chatSendButton" type="submit"
                aria-label="Send message">➤</button>

    </form>

</div>

<!-- CHATBOT WINDOW -->


    

<script>
function toggleNutritionChat() {
    const chat = document.getElementById("nutritionChat");

    if (!chat) return;

    chat.classList.toggle("chat-open");

    if (chat.classList.contains("chat-open")) {
        setTimeout(() => {
            document.getElementById("chatInput").focus();
        }, 250);
    }
}


// Safely format Gemini's Markdown-style answer.
function escapeChatHTML(text) {
    return String(text).replace(/[&<>"']/g, function(character) {
        return {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        }[character];
    });
}


function formatChatAnswer(text) {
    const lines = escapeChatHTML(text).split(/\\r?\\n/);

    let html = "";
    let paragraph = [];
    let listItems = [];

    function formatInline(value) {
        return value.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
    }

    function closeParagraph() {
        if (paragraph.length) {
            html += "<p>" + formatInline(paragraph.join(" ")) + "</p>";
            paragraph = [];
        }
    }

    function closeList() {
        if (listItems.length) {
            html += "<ul>" + listItems.map(item =>
                "<li>" + formatInline(item) + "</li>"
            ).join("") + "</ul>";

            listItems = [];
        }
    }

    for (const line of lines) {
        const trimmed = line.trim();

        if (!trimmed) {
            closeParagraph();
            closeList();
            continue;
        }

        if (/^#{1,3}\s/.test(trimmed)) {
            closeParagraph();
            closeList();

            const heading = trimmed.replace(/^#{1,3}\s*/, "");
            html += "<h3>" + formatInline(heading) + "</h3>";
            continue;
        }

        if (/^[-*•]\s/.test(trimmed)) {
            closeParagraph();

            listItems.push(trimmed.replace(/^[-*•]\s*/, ""));
            continue;
        }

        closeList();
        paragraph.push(trimmed);
    }

    closeParagraph();
    closeList();

    return html;
}


async function sendNutritionMessage(event) {
    event.preventDefault();

    const input = document.getElementById("chatInput");
    const messages = document.getElementById("chatMessages");
    const sendButton = document.getElementById("chatSendButton");

    const question = input.value.trim();

    if (!question) return;

    // Display the user's message.
    const userBubble = document.createElement("div");
    userBubble.className = "chat-bubble chat-user";
    userBubble.textContent = question;

    messages.appendChild(userBubble);

    input.value = "";
    sendButton.disabled = true;

    // Show animated typing dots.
    const botBubble = document.createElement("div");
    botBubble.className = "chat-bubble chat-bot";

    botBubble.innerHTML = `
        <span class="chat-bot-label">🌿 Scan2Health AI</span>
        <div class="chat-typing">
            <span></span>
            <span></span>
            <span></span>
        </div>
    `;

    messages.appendChild(botBubble);
    messages.scrollTop = messages.scrollHeight;

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: question
            })
        });

        const responseText = await response.text();

let data;

try {
    data = JSON.parse(responseText);
} catch (error) {
    throw new Error(
        'Server returned an error. Check the VS Code terminal for details.'
    );
}

        if (!response.ok) {
            throw new Error(data.reply || "AI request failed");
        }

        const answer = data.reply || "Sorry, no answer was received.";

        // Format the answer into readable paragraphs and lists.
        botBubble.innerHTML =
            '<span class="chat-bot-label">🌿 Scan2Health AI</span>' +
            formatChatAnswer(answer);

    } catch (error) {
        console.error("Chatbot error:", error);

        botBubble.textContent =
            "Sorry! I couldn't connect to the AI right now. Please try again.";
    }

    sendButton.disabled = false;
    input.focus();

    messages.scrollTop = messages.scrollHeight;
}
</script>

<script>

/* Scroll reveal animation */

const revealElements = document.querySelectorAll(
    ".feature-section, .goal-strip, .site-footer"
);

if ("IntersectionObserver" in window) {

    const observer = new IntersectionObserver((entries) => {

        entries.forEach(entry => {

            if (entry.isIntersecting) {
                entry.target.classList.add("is-visible");
                observer.unobserve(entry.target);
            }

        });

    }, {
        threshold: 0.12
    });

    revealElements.forEach(element => {
        element.classList.add("reveal-on-scroll");
        observer.observe(element);
    });

} else {
    revealElements.forEach(element => {
        element.classList.add("is-visible");
    });
}
</script>
</body></html>
"""

SEARCH_TEMPLATE = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Food search | Scan2Health AI</title><style>{{style|safe}}</style></head><body>
<header><div class="logo">🥗 Scan2Health <span style="color:#8ef0b4">AI</span></div><nav><a href="/">Home</a><a href="/label">Nutrition label scanner</a></nav></header><main>
<div class="hero"><div class="eyebrow">Open Food Facts database</div><h1>Find a packaged food.</h1><p class="muted">Search products and inspect the available label data. Values shown are per 100 g where provided.</p></div>
<section class="card"><form method="post"><label for="q">Product name or brand</label><input id="q" name="food_name" value="{{query}}" placeholder="Try Oreo, Maggi, cereal..." required><button class="btn" type="submit">Search products</button></form>
{% if message %}<p class="tip">{{message}}</p>{% endif %}</section>
<div class="results">{% for food in results %}<section class="resultcard"><div class="product">{% if food.image %}<img src="{{food.image}}" alt="Product pack image">{% else %}<div style="font-size:36px">🥫</div>{% endif %}<div><h3>{{food.name}}</h3><p class="muted">{{food.brand}} · {{food.quantity}}</p></div></div>
<div class="statgrid">{% for label,value,unit in [('Sugar',food.sugar,'g'),('Sodium',food.sodium,'mg'),('Protein',food.protein,'g'),('Fibre',food.fiber,'g'),('Fat',food.fat,'g'),('Energy',food.energy,'kcal')] %}<div class="stat"><small>{{label}} / 100 g</small><strong>{{value if value is not none else "Not listed"}} <small>{{unit}}</small></strong></div>{% endfor %}</div>
<p><b>Ingredients:</b> {{food.ingredients}}</p><p class="muted">Source: Open Food Facts · Barcode: {{food.code or "not listed"}}</p>
{% if food.code %}<a class="btn secondary" href="/product/{{food.code}}">Analyze this product</a>{% endif %}</section>{% endfor %}</div>
<p class="notice">Open Food Facts is a community-built database. Some records may be incomplete, inaccurate or outdated. Always check the physical package.</p></main><footer>Scan2Health AI · Product data source: Open Food Facts</footer></body></html>
"""

PRODUCT_TEMPLATE = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Product analysis | Scan2Health AI</title><style>{{style|safe}}</style></head><body>
<header><div class="logo">🥗 Scan2Health <span style="color:#8ef0b4">AI</span></div><nav><a href="/">Home</a><a href="/search">Search</a><a href="/label">Nutrition label scanner</a></nav></header><main>
<div class="hero"><div class="eyebrow">Product label analysis</div><h1>{{food.name}}</h1><p class="muted">{{food.brand}} · {{food.quantity}} · {{food.source}}</p></div>
<div class="grid"><section class="card"><h2>Nutrition data</h2><div class="statgrid">{% for label,value,unit in stats %}<div class="stat"><small>{{label}} / 100 g</small><strong>{{value if value is not none else "Not listed"}} <small>{{unit}}</small></strong></div>{% endfor %}</div><h3>Ingredients</h3><p>{{food.ingredients}}</p></section>
<section class="card"><h2>Personalized check</h2><form method="post"><label for="goal">Choose your goal</label><select id="goal" name="goal">{% for g in goals %}<option {% if g==goal %}selected{% endif %}>{{g}}</option>{% endfor %}</select><button class="btn full">Analyze label</button></form>
{% if score is not none %}<div class="scoreline"><div class="score">{{score}}<small style="font-size:18px">/100</small></div><span class="pill">{{rating}}</span></div><div class="bar"><span style="width:{{score}}%"></span></div>{% for item in warnings %}<div class="alert">⚠ {{item}}</div>{% endfor %}{% for item in tips %}<div class="tip">💡 {{item}}</div>{% endfor %}{% endif %}
<p class="notice">Rule-based educational estimate only. Missing nutrients are not treated as zero. It is not a medical assessment.</p></section></div></main><footer>Scan2Health AI · Verify label details on the package</footer></body></html>
"""

BARCODE_TEMPLATE = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Nutrition Label Scanner | Scan2Health AI</title>
<style>
{{style|safe}}

/* SCAN2HEALTH SCANNER DESIGN */

.scanner-body {
    background: linear-gradient(135deg,#f3fff1,#e5f8df,#fafff8);
    min-height: 100vh;
}

.scanner-header {
    background: rgba(255,255,255,.92);
    color: #145b32;
    box-shadow: 0 4px 25px #145b3210;
    border-bottom: 1px solid #d8f0d5;
}

.scanner-header a {
    color: #145b32;
}

.scanner-page {
    max-width: 1250px;
    padding: 35px 24px 65px;
}

.scanner-hero {
    text-align: center;
    padding: 25px 0 35px;
}

.scanner-hero h1 {
    font-size: clamp(30px,4vw,46px);
    color: #145b32;
    margin: 12px 0;
    font-weight: 850;
}

.scanner-hero h1 span {
    color: #13a653;
}

.scanner-hero p {
    color: #64816c;
    font-size: 16px;
    max-width: 720px;
    margin: auto;
    line-height: 1.7;
}

.scanner-card {
    background: rgba(255,255,255,.88);
    border: 1px solid #d4efcf;
    border-radius: 25px;
    padding: 28px;
    margin-bottom: 25px;
    box-shadow: 0 12px 35px #278d3710;
    transition: .35s ease;
}

.scanner-card:hover {
    box-shadow: 0 18px 40px #278d3720;
    transform: translateY(-3px);
}

.scanner-card h2 {
    color: #145b32;
    font-size: 22px;
    margin-top: 0;
}

.scanner-upload-zone {
    border: 2px dashed #54bd70;
    border-radius: 20px;
    padding: 35px 20px;
    text-align: center;
    background: linear-gradient(135deg,#f3fff0,#e7f9e8);
    transition: .35s ease;
}

.scanner-upload-zone:hover {
    border-color: #078c43;
    background: #e5fbe7;
    box-shadow: 0 0 25px #31b75a25;
}

.upload-icon {
    font-size: 48px;
    display: block;
    margin-bottom: 12px;
    animation: scannerFloat 3s ease-in-out infinite;
}

@keyframes scannerFloat {
    0%,100% { transform: translateY(0); }
    50% { transform: translateY(-9px); }
}

.scanner-upload-zone h3 {
    color: #145b32;
    margin: 8px 0;
}

.scanner-upload-zone p {
    color: #78917d;
    font-size: 14px;
}

.scanner-file {
    max-width: 100%;
    margin: 15px auto;
    padding: 12px;
    background: white;
    border-radius: 12px;
}

.scanner-preview {
    display: none;
    max-width: min(100%,430px);
    max-height: 330px;
    object-fit: contain;
    margin: 20px auto;
    border-radius: 16px;
    border: 2px solid #c7ebcb;
    box-shadow: 0 8px 25px #145b3220;
}

.scanner-success {
    color: #078b43;
    font-weight: 750;
    margin: 12px 0;
}

.scanner-button {
    background: linear-gradient(110deg,#079447,#22c55e);
    color: white;
    border: none;
    padding: 15px 25px;
    border-radius: 14px;
    font-size: 16px;
    font-weight: 750;
    cursor: pointer;
    transition: .3s ease;
    box-shadow: 0 7px 18px #16a34a30;
}

.scanner-button:hover {
    transform: translateY(-3px);
    box-shadow: 0 12px 25px #16a34a45;
}

.scanner-button:disabled {
    opacity: .6;
    cursor: wait;
}

.scanner-grid {
    display: grid;
    grid-template-columns: repeat(2,minmax(0,1fr));
    gap: 18px;
}

.scanner-field input,
.scanner-field select,
.scanner-card textarea {
    width: 100%;
    padding: 14px;
    border: 1px solid #d4e9d6;
    border-radius: 12px;
    background: #fbfffb;
    font-size: 15px;
    margin-top: 8px;
    outline: none;
}

.scanner-field input:focus,
.scanner-field select:focus,
.scanner-card textarea:focus {
    border-color: #20aa54;
    box-shadow: 0 0 0 3px #20aa5418;
}

.scanner-field label {
    color: #285e39;
    font-weight: 650;
}

.scanner-card .tip {
    background: #effbef;
    color: #46734e;
    border-radius: 12px;
    padding: 14px;
    line-height: 1.6;
}

.scanner-card .notice {
    background: #f0faef;
    border-radius: 12px;
    padding: 14px;
}

@media(max-width:700px) {
    .scanner-grid {
        grid-template-columns: 1fr;
    }

    .scanner-card {
        padding: 19px;
    }

    .scanner-page {
        padding: 20px 14px 40px;
    }
}

@media(prefers-reduced-motion:reduce) {
    .upload-icon,
    .scanner-card {
        animation: none !important;
        transition: none !important;
    }
}
</style>

<script src="https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js"></script></head><body>
<header><div class="logo">🥗 Scan2Health <span style="color:#8ef0b4">AI</span></div><nav><a href="/">Home</a><a href="/search">Food search</a><a href="/label">Nutrition label scanner</a></nav></header><main>
<div class="hero"><div class="eyebrow">Photo-based nutrition analysis</div><h1>Scan the nutrition label.</h1><p class="muted">Take or upload a clear photo of the nutrition facts on the back of your packet. OCR will try to read it, then you can check and correct the values before analysis.</p></div>

<section class="scanner-card">

    <h2>📷 Upload Nutrition Label</h2>

    <div class="scanner-upload-zone">

        <span class="upload-icon">🥗</span>

        <h3>Drop your nutrition label here</h3>

        <p>Upload the backside of your food packet
        showing its nutrition facts.</p>

        <input
            class="scanner-file"
            id="labelImage"
            type="file"
            accept="image/*"
            capture="environment"
        >

        <img
            id="preview"
            class="scanner-preview"
            alt="Uploaded nutrition label preview"
        >

        <div id="uploadMeta" class="scanner-success"
             style="display:none">
            ✓ Image uploaded successfully!
        </div>

    </div>

    <br>

    <button class="scanner-button"
            type="button"
            id="readBtn"
            onclick="readLabel()">
        ✨ Read Nutrition Values
    </button>

    <div id="ocrStatus" class="tip">
        Tip: Use a clear, straight and well-lit photo.
    </div>

</section>

<section class="scanner-card"><h2>2. Confirm nutrition values</h2><p class="muted">Values should be per 100 g (or per 100 ml for drinks). OCR can misread numbers—please verify them against the package.</p>
<form method="post" action="/label/analyze"><label for="foodName">Product name (optional)</label><input id="foodName" name="food_name" placeholder="e.g. Masala oats">
<label for="goal">Your food goal</label><select id="goal" name="goal">{% for g in goals %}<option>{{g}}</option>{% endfor %}</select>
<div class="scanner-grid">
<div class="scanner-field"><label for="energy">Energy <small>(kcal)</small></label><input id="energy" name="energy" type="number" step="any" min="0" placeholder="kcal"></div>
<div class="scanner-field"><label for="sugar">Total sugar <small>(g)</small></label><input id="sugar" name="sugar" type="number" step="any" min="0" placeholder="g"></div>
<div class="scanner-field"><label for="sodium">Sodium <small>(mg)</small></label><input id="sodium" name="sodium" type="number" step="any" min="0" placeholder="mg"></div>
<div class="scanner-field"><label for="protein">Protein <small>(g)</small></label><input id="protein" name="protein" type="number" step="any" min="0" placeholder="g"></div>
<div class="scanner-field"><label for="fiber">Fibre <small>(g)</small></label><input id="fiber" name="fiber" type="number" step="any" min="0" placeholder="g"></div>
<div class="scanner-field"><label for="fat">Total fat <small>(g)</small></label><input id="fat" name="fat" type="number" step="any" min="0" placeholder="g"></div>
</div><label for="rawText">Text detected from photo (optional)</label><textarea id="rawText" name="raw_text" rows="5" style="width:100%;padding:12px;border:1px solid #cfdfd4;border-radius:10px;font:inherit" placeholder="OCR text will appear here. You can also paste label text."></textarea>
<button class="btn full" type="submit">✨ Analyze confirmed nutrition</button></form></section>
<p class="notice">OCR runs in your browser using Tesseract.js. It may make mistakes, especially with curved, blurry or multilingual labels. The analysis is an educational estimate, not medical advice or an official food rating.</p></main><footer>Scan2Health AI · Nutrition values confirmed by user</footer>
<script>
const fileInput=document.getElementById('labelImage'), preview=document.getElementById('preview');
fileInput.addEventListener('change',()=>{const f=fileInput.files[0];if(!f)return;preview.src=URL.createObjectURL(f);preview.style.display='block';document.getElementById('ocrStatus').textContent='Photo loaded. Press “Read nutrition values from photo”.';});
function findValue(text, labels){
 const lines=text.split(/\\n/); const labelPattern=new RegExp('(?:'+labels.join('|')+')','i');
 for(let i=0;i<lines.length;i++){if(labelPattern.test(lines[i])){let m=lines[i].match(/(?:\\d+[.,]?\\d*|[.,]\\d+)/);if(m)return parseFloat(m[0].replace(',','.'));if(lines[i+1]){m=lines[i+1].match(/(?:\\d+[.,]?\\d*|[.,]\\d+)/);if(m)return parseFloat(m[0].replace(',','.'));}}}return null;
}
async function readLabel() {
    const file = fileInput.files[0];
    const status = document.getElementById('ocrStatus');
    const btn = document.getElementById('readBtn');

    if (!file) {
        status.textContent = 'Please choose or take a photo first.';
        return;
    }

    btn.disabled = true;
    status.textContent = 'AI is reading your nutrition label...';

    try {
        const formData = new FormData();
        formData.append('image', file);

        const response = await fetch('/api/scan-label', {
            method: 'POST',
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || 'Image scanning failed.');
        }

        document.getElementById('rawText').value =
            JSON.stringify(data, null, 2);

        const fields = [
            'energy', 'sugar', 'sodium',
            'protein', 'fiber', 'fat'
        ];

        fields.forEach(field => {
            const value = data[field];

            if (typeof value === 'number' && Number.isFinite(value)) {
                document.getElementById(field).value = value;
            } else {
                document.getElementById(field).value = '';
            }
        });

        if (data.basis === 'per 100 g') {
            status.textContent =
                'AI reading complete. Values detected per 100 g. Please verify every number against the packet before analyzing.';
        } else {
            status.textContent =
                'AI reading complete, but the values are not confirmed as per 100 g. Please check the packet and do not analyze these values yet.';
        }

        if (data.uncertain_fields && data.uncertain_fields.length > 0) {
            status.textContent +=
                ' Unclear fields: ' + data.uncertain_fields.join(', ');
        }

        if (data.notes) {
            status.textContent += ' ' + data.notes;
        }

   } catch (error) {
    console.error('AI scanning error:', error);
    status.textContent =
        'Scanning failed or timed out. Please try a smaller, clearer image.';
} finally {
    btn.disabled = false;
  }
}
</script>

</body>
</html>
"""

LABEL_RESULT_TEMPLATE = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Nutrition analysis | Scan2Health AI</title><style>{{style|safe}}</style></head><body>
<header><div class="logo">🥗 Scan2Health <span style="color:#8ef0b4">AI</span></div><nav><a href="/">Home</a><a href="/search">Food search</a><a href="/label">Scan another label</a></nav></header><main>
<div class="hero"><div class="eyebrow">Nutrition label analysis · {{goal}}</div><h1>{{food_name}}</h1><p class="muted">Analysis uses the values you confirmed. Values are interpreted per 100 g / 100 ml.</p></div>
<div class="grid"><section class="card"><h2>Nutrition facts</h2><div class="statgrid">{% for label,value,unit in stats %}<div class="stat"><small>{{label}} / 100 g</small><strong>{{value if value is not none else "Not entered"}} <small>{{unit}}</small></strong></div>{% endfor %}</div></section>
<section class="card"><h2>Food choice assessment</h2><div class="scoreline"><div class="score">{{score}}<small style="font-size:18px">/100</small></div><span class="pill">{{rating}}</span></div><div class="bar"><span style="width:{{score}}%"></span></div><h3>What to watch</h3>{% for item in warnings %}<div class="alert">⚠ {{item}}</div>{% endfor %}{% for item in tips %}<div class="tip">💡 {{item}}</div>{% endfor %}<p class="notice">This is a transparent educational rule-based estimate, not a medical assessment. It does not diagnose conditions or determine whether a food is safe for you. Check serving size and the original package.</p><a class="btn full" href="/label">Analyze another label</a></section></div></main><footer>Scan2Health AI · Always verify OCR values</footer></body></html>
"""



def nutrition_stats(food):
    return [
        ("Sugar", food.get("sugar"), "g"),
        ("Sodium", food.get("sodium"), "mg"),
        ("Protein", food.get("protein"), "g"),
        ("Fibre", food.get("fiber"), "g"),
        ("Fat", food.get("fat"), "g"),
        ("Energy", food.get("energy"), "kcal"),
    ]


@app.route("/", methods=["GET", "POST"])
def home():
    selected = request.form.get("product", "chips")
    goal = request.form.get("goal", "Fitness / Muscle Gain")
    if selected not in DEMO_PRODUCTS:
        selected = "chips"
    if goal not in GOALS:
        goal = GOALS[0]

    result = DEMO_PRODUCTS[selected] if request.method == "POST" else None
    score, rating, warnings, tips = (None, "", [], [])
    if result:
        score, rating, warnings, tips = analyze_food(result, goal)
    return render_template_string(
        HOME_TEMPLATE, style=BASE_STYLE, products=DEMO_PRODUCTS, goals=GOALS,
        selected=selected, goal=goal, result=result, score=score, rating=rating,
        warnings=warnings, tips=tips, stats=nutrition_stats(result) if result else []
    )


@app.route("/search", methods=["GET", "POST"])
def search_food():
    results, message, query = [], "", ""
    if request.method == "POST":
        query = request.form.get("food_name", "").strip()[:120]
        if not query:
            message = "Enter a product name to search."
        else:
            try:
                response = requests.get(
                    OFF_SEARCH_URL,
                    params={"search_terms": query, "search_simple": 1, "action": "process",
                            "json": 1, "page_size": 8, "fields":
                            "product_name,brands,image_front_small_url,image_url,code,nutriments,ingredients_text,quantity"},
                    headers=OFF_HEADERS, timeout=20
                )
                response.raise_for_status()
                payload = response.json()
                results = [product_from_off(item) for item in payload.get("products", [])]
                if not results:
                    message = "No products found. Try another spelling or brand."
            except requests.RequestException:
                message = "Could not reach Open Food Facts. Check your internet connection and try again."
            except (ValueError, TypeError):
                message = "The food database returned an unexpected response. Please try again."
    return render_template_string(SEARCH_TEMPLATE, style=BASE_STYLE, results=results, message=message, query=query)


@app.route("/product", methods=["GET"])
def product_by_query():
    code = request.args.get("code", "").strip()
    if not code or not code.isdigit() or len(code) > 20:
        return "Please enter a valid numeric barcode.", 400
    return lookup_product(code)


@app.route("/product/<barcode>", methods=["GET", "POST"])
def product_page(barcode):
    return lookup_product(barcode)


def lookup_product(barcode):
    if not barcode.isdigit() or len(barcode) > 20:
        return "Invalid barcode.", 400
    try:
        food = fetch_off_product(barcode)
    except requests.RequestException:
        return "Could not connect to Open Food Facts. Check your internet connection.", 502
    if not food:
        return "Product not found in Open Food Facts. Try searching by name.", 404

    goal = request.form.get("goal", GOALS[0])
    if goal not in GOALS:
        goal = GOALS[0]
    score = rating = None
    warnings, tips = [], []
    if request.method == "POST":
        score, rating, warnings, tips = analyze_food(food, goal)
    return render_template_string(PRODUCT_TEMPLATE, style=BASE_STYLE, food=food, stats=nutrition_stats(food),
                                 goals=GOALS, goal=goal, score=score, rating=rating,
                                 warnings=warnings, tips=tips)


@app.route("/label", methods=["GET"])
def barcode_scanner():
    return render_template_string(BARCODE_TEMPLATE, style=BASE_STYLE, goals=GOALS)



@app.route("/api/scan-label", methods=["POST"])
def scan_label_with_ai():
    try:
        image = request.files.get("image")

        if not image:
            return jsonify({"error": "Please upload a nutrition label photo."}), 400

        mime_type = image.mimetype

        if mime_type not in ["image/jpeg", "image/png", "image/webp"]:
            return jsonify({"error": "Please upload a JPG, PNG or WEBP image."}), 400

        image_bytes = image.read()

        if not image_bytes:
            return jsonify({"error": "The uploaded image is empty."}), 400

        prompt = """
        You are an expert nutrition label reader.

        Carefully examine the attached food nutrition label.

        Extract only clearly visible values. Never guess.

        Return valid JSON only:

        {
          "energy": null,
          "sugar": null,
          "sodium": null,
          "protein": null,
          "fiber": null,
          "fat": null,
          "basis": "unknown",
          "uncertain_fields": [],
          "notes": ""
        }

        Rules:
        - Energy must be in kcal.
        - Sugar, protein, fiber and fat must be in grams.
        - Sodium must be in milligrams.
        - If both kJ and kcal are printed, use the printed kcal.
        - If only kJ is printed, convert kJ to kcal by dividing by 4.184.
        - Never confuse serving size with calories.
        - Identify whether values are per 100 g, per 100 ml,
          per serving, or unknown.
        - Use null for unclear values.
        """

        image_part = types.Part.from_bytes(
            data=image_bytes,
            mime_type=mime_type
        )

        response = client.models.generate_content(
            model="gemini-3.8-flash",
            contents=[prompt, image_part],
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                http_options=types.HttpOptions(timeout=30000)
            )
        )

        result = json.loads(response.text)
        return jsonify(result)

    except Exception as e:
        import traceback
        print("IMAGE SCANNING ERROR:")
        traceback.print_exc()

        return jsonify({
            "error": str(e)
        }), 500


@app.route("/label/analyze", methods=["POST"])
def analyze_uploaded_label():
    goal = request.form.get("goal", GOALS[0])
    if goal not in GOALS:
        goal = GOALS[0]
    food_name = request.form.get("food_name", "Scanned food label").strip()[:120] or "Scanned food label"
    food = {key: number_or_none(request.form.get(key)) for key in ["energy", "sugar", "sodium", "protein", "fiber", "fat"]}
    if all(value is None for value in food.values()):
        return "No nutrition values were entered. Return to the label scanner and enter at least one value.", 400
    score, rating, warnings, tips = analyze_food(food, goal)
    if food.get("energy") is None:
        tips.append("Energy (kcal) was not entered; compare calories per serving on the package.")
    if request.form.get("raw_text", "").strip():
        tips.append("OCR text was captured for reference. Confirm each number manually; text extraction may confuse digits or units.")
    stats = [
        ("Energy", food.get("energy"), "kcal"),
        ("Sugar", food.get("sugar"), "g"),
        ("Sodium", food.get("sodium"), "mg"),
        ("Protein", food.get("protein"), "g"),
        ("Fibre", food.get("fiber"), "g"),
        ("Fat", food.get("fat"), "g"),
    ]
    return render_template_string(LABEL_RESULT_TEMPLATE, style=BASE_STYLE, food_name=food_name,
        goal=goal, score=score, rating=rating, warnings=warnings, tips=tips, stats=stats)


@app.route("/api/lookup/<barcode>")
def api_lookup(barcode):
    if not barcode.isdigit() or len(barcode) > 20:
        return jsonify(success=False, message="Invalid barcode."), 400
    try:
        food = fetch_off_product(barcode)
    except requests.RequestException:
        return jsonify(success=False, message="Food database is unavailable right now."), 502
    if not food:
        return jsonify(success=False, message="Product not found."), 404
    return jsonify(success=True, product=food)


if __name__ == "__main__":
    # debug=True is convenient during local development; turn it off for a public deployment.
    app.run(host="127.0.0.1", port=5000, debug=True)
