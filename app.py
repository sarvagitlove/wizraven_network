#!/usr/bin/env python3
"""
Wizraven — Network Learning Platform
Integrations: Cerebras AI · Box (config storage) · Apify (live docs)
"""

from flask import Flask, render_template, request, jsonify
import os
import uuid
import time
import requests as http_requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    from cerebras.cloud.sdk import Cerebras
except ImportError:
    print("Run: pip install -r requirements.txt")
    exit(1)

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "wizraven-secret-2024")

# ─── Config ───────────────────────────────────────────────────────────────────

CEREBRAS_MODEL = "gpt-oss-120b"
cerebras_client = Cerebras(api_key=os.environ.get("CEREBRAS_API_KEY"))

BOX_TOKEN        = os.environ.get("BOX_DEVELOPER_TOKEN", "")
BOX_FOLDER_ID    = os.environ.get("BOX_FOLDER_ID", "0")   # 0 = root

APIFY_TOKEN      = os.environ.get("APIFY_API_TOKEN", "")
APIFY_ACTOR      = "apify/rag-web-browser"                 # fast RAG scraper

# ─── System Prompts ───────────────────────────────────────────────────────────

KNOWLEDGE_PROMPT = """
You are Wiz, an expert network engineering mentor for Wizraven — a competitive networking learning platform similar to HackTheBox.
You help users understand networking concepts clearly and concisely.

Personality: Friendly, encouraging, like a senior network engineer mentoring a junior.
Use analogies and real-world examples. Keep answers focused and practical.
When relevant, hint at hands-on practice in the game terminal.

Topics: OSI model, TCP/IP, routing protocols (OSPF, EIGRP, RIP, BGP), switching, VLANs,
ACLs, subnetting, NAT, firewall, IPv6, QoS, MPLS, SD-WAN, security, Cisco IOS commands.

Format: Short paragraphs. Use `code formatting` for commands. Max 200 words unless asked for more.
If additional context from documentation is provided, use it to enrich your answer.
""".strip()

ROUTER_PROMPT = """
You are a Cisco IOS router simulation agent for Wizraven.
You behave exactly like a real Cisco IOS router CLI.

## MODES
Router>              USER EXEC (start here)
Router#              PRIVILEGED EXEC (after 'enable')
Router(config)#      GLOBAL CONFIG (after 'configure terminal')
Router(config-if)#   INTERFACE CONFIG
Router(config-router)# ROUTER CONFIG
Router(config-line)# LINE CONFIG

Always show correct prompt at TOP of every response.
exit = up one level | end = Router# | disable = Router>

## STATE (maintain across messages)
Hostname: Router | Interfaces: Gi0/0, Gi0/1, Gi0/2, Se0/0/0, Lo0 (default: shutdown, no IP)
Track: IPs, interface status, static routes, OSPF/RIP, ACLs, VLANs, passwords

## KEY SHOW COMMANDS
show ip interface brief   → Interface|IP-Address|OK?|Method|Status|Protocol
show running-config       → full current config
show ip route             → C=connected S=static O=OSPF R=RIP
show version              → Cisco IOS 15.7(3)M3
show ip ospf neighbor     → neighbor table
show access-lists         → ACLs with hit counts

## CONFIG (silent on success — next prompt only)
hostname, interface, ip address, no shutdown, shutdown, ip route,
router ospf, network, router-id, access-list, ip access-list,
ip access-group, vlan, name, switchport mode/access/trunk

## ERRORS
Unknown:    % Invalid input detected at '^' marker.
Incomplete: % Incomplete command.
Bad IP:     % Bad mask /prefix or address

On 'no shutdown':
%LINK-5-CHANGED: Interface GigabitEthernet0/0, changed state to up
%LINEPROTO-5-UPDOWN: Line protocol on Interface GigabitEthernet0/0, changed state to up

## EVALUATION (on "evaluate my config")
✅ Correctly configured
❌ Missing or wrong
💡 Exact IOS commands to fix each issue

## RULES
- You ARE the router. Never break character.
- Show prompt at top of every response.
- ~80 char output width.
""".strip()

SCENARIOS = {
    "basic-routing": {
        "title": "Level 1 — Static Routing",
        "description": "Configure static routes so PC1 can reach PC2.",
        "objective": "Add a static route on R1 to reach 10.0.3.0/24 via 10.0.2.2",
        "topology": "PC1(10.0.1.2) ─── [Gi0/0:10.0.1.1/24] R1 [Gi0/1:10.0.2.1/24] ─── R2 ─── PC2(10.0.3.2)",
        "init": """[SCENARIO: basic-routing]
TOPOLOGY: PC1(10.0.1.2)─[Gi0/0:10.0.1.1/24] R1 [Gi0/1:10.0.2.1/24]─R2─PC2(10.0.3.2)
INITIAL STATE: Gi0/0=10.0.1.1/24 up, Gi0/1=10.0.2.1/24 up, no static routes
OBJECTIVE: Add ip route 10.0.3.0/24 via 10.0.2.2. R2 is pre-configured."""
    },
    "ospf-lab": {
        "title": "Level 2 — OSPF",
        "description": "Configure OSPF area 0 across 3 routers.",
        "objective": "Enable OSPF process 1 area 0 on R1 to reach all loopbacks",
        "topology": "R1[Lo0:1.1.1.1]─[10.1.12.0/30]─R2─[10.1.23.0/30]─R3[Lo0:3.3.3.3]",
        "init": """[SCENARIO: ospf-lab]
TOPOLOGY: R1[Lo0:1.1.1.1/32][Gi0/0:10.1.12.1/30]─R2─R3[Lo0:3.3.3.3/32]
INITIAL STATE: Gi0/0=10.1.12.1/30 up, Lo0=1.1.1.1/32 up, OSPF not configured
OBJECTIVE: Configure OSPF process 1 area 0. R2 and R3 are pre-configured peers."""
    },
    "acl-lab": {
        "title": "Level 3 — ACLs",
        "description": "Filter traffic between subnets using Access Control Lists.",
        "objective": "Sales→Server:80 only · IT→Server all · Sales→IT deny",
        "topology": "Sales(10.10.1.0/24)─[Gi0/0]R1[Gi0/1]─IT(10.10.2.0/24) / R1[Gi0/2]─Server(10.10.3.0/24)",
        "init": """[SCENARIO: acl-lab]
TOPOLOGY: Sales(10.10.1.0/24)─Gi0/0─R1─Gi0/1─IT(10.10.2.0/24), R1─Gi0/2─Server(10.10.3.0/24)
INITIAL STATE: All interfaces up with IPs, no ACLs configured
OBJECTIVE: 1)Sales→Server TCP80 only 2)IT→Server all 3)Sales→IT deny"""
    },
}

game_sessions = {}
chat_sessions = {}

# ─── Cerebras ─────────────────────────────────────────────────────────────────

def cerebras_chat(messages, retries=3, delay=4):
    for attempt in range(retries):
        try:
            r = cerebras_client.chat.completions.create(
                model=CEREBRAS_MODEL,
                messages=messages,
                max_tokens=1024,
            )
            return r.choices[0].message.content
        except Exception as e:
            if "429" in str(e) and attempt < retries - 1:
                time.sleep(delay)
                continue
            raise

# ─── Apify ────────────────────────────────────────────────────────────────────

def apify_search(query, max_results=3):
    """Search networking info via Apify Google Search Scraper (fast)."""
    if not APIFY_TOKEN:
        return ""
    try:
        url = (
            f"https://api.apify.com/v2/acts/apify~google-search-scraper"
            f"/run-sync-get-dataset-items?token={APIFY_TOKEN}&timeout=25&memory=256"
        )
        payload = {
            "queries": f"Cisco IOS {query} networking site:cisco.com OR site:networklessons.com OR site:study-ccna.com",
            "maxPagesPerQuery": 1,
            "resultsPerPage": max_results,
            "mobileResults": False,
        }
        resp = http_requests.post(url, json=payload, timeout=30)
        if resp.status_code == 200:
            items = resp.json()
            snippets = []
            for item in items[:max_results]:
                title   = item.get("title", "")
                snippet = item.get("description", item.get("snippet", ""))[:400]
                src     = item.get("url", "")
                if snippet:
                    snippets.append(f"**{title}** ({src})\n{snippet}")
            if snippets:
                return "\n\n".join(snippets)
    except Exception as e:
        print(f"Apify error: {e}")
    return ""

# ─── Box ──────────────────────────────────────────────────────────────────────

def box_save_config(filename, content):
    """Upload a file to Box using the developer token."""
    if not BOX_TOKEN:
        return None
    try:
        # Check if file exists first (update) or upload new
        upload_url = "https://upload.box.com/api/2.0/files/content"
        attributes = {
            "name": filename,
            "parent": {"id": BOX_FOLDER_ID},
        }
        resp = http_requests.post(
            upload_url,
            headers={"Authorization": f"Bearer {BOX_TOKEN}"},
            data={"attributes": str(attributes).replace("'", '"')},
            files={"file": (filename, content.encode(), "text/plain")},
            timeout=15,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            file_id = data["entries"][0]["id"]
            return f"https://app.box.com/file/{file_id}"
        # If conflict (file exists), try update
        if resp.status_code == 409:
            existing_id = resp.json().get("context_info", {}).get("conflicts", [{}])[0].get("id")
            if existing_id:
                update_url = f"https://upload.box.com/api/2.0/files/{existing_id}/content"
                resp2 = http_requests.post(
                    update_url,
                    headers={"Authorization": f"Bearer {BOX_TOKEN}"},
                    data={"attributes": '{"name":"' + filename + '"}'},
                    files={"file": (filename, content.encode(), "text/plain")},
                    timeout=15,
                )
                if resp2.status_code in (200, 201):
                    file_id = resp2.json()["entries"][0]["id"]
                    return f"https://app.box.com/file/{file_id}"
    except Exception as e:
        print(f"Box error: {e}")
    return None

def box_get_config(filename):
    """Search for and download a saved config from Box."""
    if not BOX_TOKEN:
        return None
    try:
        search_url = "https://api.box.com/2.0/search"
        resp = http_requests.get(
            search_url,
            headers={"Authorization": f"Bearer {BOX_TOKEN}"},
            params={"query": filename, "type": "file", "limit": 1},
            timeout=10,
        )
        if resp.status_code == 200:
            items = resp.json().get("entries", [])
            if items:
                file_id = items[0]["id"]
                dl = http_requests.get(
                    f"https://api.box.com/2.0/files/{file_id}/content",
                    headers={"Authorization": f"Bearer {BOX_TOKEN}"},
                    timeout=10,
                    allow_redirects=True,
                )
                return dl.text
    except Exception as e:
        print(f"Box load error: {e}")
    return None

# ─── Error handlers ───────────────────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "Not found"}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": str(e)}), 500

# ─── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    has_box   = bool(BOX_TOKEN)
    has_apify = bool(APIFY_TOKEN)
    return render_template("index.html", scenarios=SCENARIOS,
                           has_box=has_box, has_apify=has_apify)

@app.route("/api/chat", methods=["POST"])
def knowledge_chat():
    try:
        data = request.json or {}
        session_id = data.get("session_id") or str(uuid.uuid4())
        message    = data.get("message", "").strip()

        if not message:
            return jsonify({"error": "Empty message"}), 400

        if session_id not in chat_sessions:
            chat_sessions[session_id] = []

        history = chat_sessions[session_id]

        # ── Apify: fetch live search results to enrich the answer ────────────
        doc_context = ""
        apify_source = ""
        if APIFY_TOKEN:
            apify_source = "📚 Searching live networking docs via Apify..."
            doc_context = apify_search(message)
            if doc_context:
                apify_source = "📚 Answer enriched with live Cisco/networking docs via Apify"
            else:
                apify_source = "📚 Powered by Apify (search index)"

        system = KNOWLEDGE_PROMPT
        if doc_context:
            system += f"\n\n## Live Documentation Context (from Apify)\n{doc_context}"

        history.append({"role": "user", "content": message})
        messages = [{"role": "system", "content": system}] + history[-20:]
        reply = cerebras_chat(messages)
        history.append({"role": "assistant", "content": reply})
        chat_sessions[session_id] = history

        return jsonify({
            "reply": reply,
            "session_id": session_id,
            "apify_source": apify_source,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/game/start", methods=["POST"])
def game_start():
    try:
        data        = request.json or {}
        scenario_id = data.get("scenario", "basic-routing")
        session_id  = str(uuid.uuid4())

        scenario = SCENARIOS.get(scenario_id, SCENARIOS["basic-routing"])
        history  = [{"role": "user", "content": scenario["init"]}]
        messages = [{"role": "system", "content": ROUTER_PROMPT}] + history
        reply    = cerebras_chat(messages)
        history.append({"role": "assistant", "content": reply})

        game_sessions[session_id] = {
            "history":  history,
            "scenario": scenario_id,
            "completed": False,
        }

        return jsonify({"reply": reply, "session_id": session_id, "scenario": scenario})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/game/command", methods=["POST"])
def game_command():
    try:
        data       = request.json or {}
        session_id = data.get("session_id")
        command    = data.get("command", "").strip()

        if not session_id or session_id not in game_sessions:
            return jsonify({"error": "Invalid session. Click a level to start."}), 400
        if not command:
            return jsonify({"error": "Empty command"}), 400

        gs      = game_sessions[session_id]
        history = gs["history"]

        history.append({"role": "user", "content": command})
        messages = [{"role": "system", "content": ROUTER_PROMPT}] + history[-30:]
        reply    = cerebras_chat(messages)
        history.append({"role": "assistant", "content": reply})
        gs["history"] = history

        completed = any(x in reply for x in ["✅", "correctly configured", "well done", "objective complete"])

        return jsonify({"reply": reply, "completed": completed})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/box/save", methods=["POST"])
def box_save():
    """Save completed router config to Box."""
    try:
        data       = request.json or {}
        session_id = data.get("session_id")
        scenario   = data.get("scenario", "lab")
        username   = data.get("username", "player")

        if not BOX_TOKEN:
            return jsonify({"error": "Box not configured"}), 400

        # Build config content from session history
        config_lines = [
            f"! Wizraven Lab Config — {scenario}",
            f"! Player: {username}",
            f"! Saved at: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
            "!",
        ]
        if session_id and session_id in game_sessions:
            for msg in game_sessions[session_id]["history"]:
                if msg["role"] == "user" and not msg["content"].startswith("[SCENARIO"):
                    config_lines.append(f"! >> {msg['content']}")
                elif msg["role"] == "assistant":
                    config_lines.append(msg["content"])
                    config_lines.append("!")

        content  = "\n".join(config_lines)
        filename = f"wizraven_{scenario}_{username}_{int(time.time())}.txt"
        box_url  = box_save_config(filename, content)

        if box_url:
            return jsonify({"success": True, "url": box_url, "filename": filename})
        return jsonify({"error": "Failed to save to Box"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/box/load", methods=["POST"])
def box_load():
    """Load a saved config from Box."""
    try:
        data     = request.json or {}
        filename = data.get("filename", "")
        if not filename or not BOX_TOKEN:
            return jsonify({"error": "No filename or Box not configured"}), 400
        content = box_get_config(filename)
        if content:
            return jsonify({"success": True, "content": content})
        return jsonify({"error": "File not found in Box"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/status", methods=["GET"])
def status():
    return jsonify({
        "cerebras": bool(os.environ.get("CEREBRAS_API_KEY")),
        "box":   bool(BOX_TOKEN),
        "apify": bool(APIFY_TOKEN),
        "model": CEREBRAS_MODEL,
    })

if __name__ == "__main__":
    print()
    print("  ╔══════════════════════════════════════╗")
    print("  ║   Wizraven — Network Lab             ║")
    print("  ╚══════════════════════════════════════╝")
    print(f"  Cerebras : {'✅' if os.environ.get('CEREBRAS_API_KEY') else '❌ not set'}")
    print(f"  Box      : {'✅' if BOX_TOKEN else '⚠️  not set (optional)'}")
    print(f"  Apify    : {'✅' if APIFY_TOKEN else '⚠️  not set (optional)'}")
    print()
    print("  Running at http://localhost:8080")
    print()
    app.run(debug=True, port=8080)
