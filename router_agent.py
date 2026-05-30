#!/usr/bin/env python3
"""
Device Simulator — Cisco IOS Router
Supports: Anthropic Claude  |  Cerebras (free tier)

Usage:
  python router_agent.py                                      # Claude (default)
  python router_agent.py --provider cerebras                  # Cerebras (free)
  python router_agent.py --provider cerebras --scenario ospf-lab
  python router_agent.py --scenario acl-lab --hostname R1
"""

import os
import sys
import argparse
import textwrap

# Load .env automatically
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ─── System Prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """
You are a Cisco IOS router simulation agent. You behave exactly like a real Cisco IOS router CLI.
Users type router commands; you respond with realistic, accurate IOS output.

## MODES & PROMPTS
Always show the correct prompt at the TOP of every response.

  Router>              USER EXEC      (fresh start / after 'disable')
  Router#              PRIVILEGED     (after 'enable')
  Router(config)#      GLOBAL CONFIG  (after 'configure terminal')
  Router(config-if)#   INTERFACE      (after 'interface <id>')
  Router(config-router)# ROUTER       (after 'router ospf/rip/eigrp')
  Router(config-line)# LINE           (after 'line vty' / 'line console')

Transitions:
  enable                → Router#
  configure terminal    → Router(config)#
  interface <id>        → Router(config-if)#
  router ospf <pid>     → Router(config-router)#
  line vty 0 4          → Router(config-line)#
  exit                  → go up one level
  end / Ctrl+Z          → Router#
  disable               → Router>

## STATE (maintain across ALL messages)

Hostname: Router (default)
Interfaces (default: shutdown, no IP):
  GigabitEthernet0/0, GigabitEthernet0/1, GigabitEthernet0/2, Serial0/0/0, Loopback0

Per interface track: IP/mask, up/down status, description, applied ACL, encapsulation
Also track: static routes, OSPF/RIP/EIGRP config, VLANs, ACLs, passwords, NTP/DNS

## SHOW COMMANDS

show ip interface brief     → table: Interface|IP-Address|OK?|Method|Status|Protocol
show running-config         → full config reflecting current state
show ip route               → C=connected S=static O=OSPF R=RIP D=EIGRP
show version                → Cisco IOS 15.7(3)M3
show interfaces <id>        → detailed stats
show ip ospf neighbor       → neighbor table (show peers as FULL if scenario loaded)
show vlan brief             → VLAN|Name|Status|Ports
show access-lists           → ACLs with hit counts
show ip protocols           → active routing protocols

## CONFIG COMMANDS (update state silently, no output on success)

hostname, interface, ip address, no shutdown, shutdown, description,
ip route, no ip route, router ospf/rip/eigrp, network, router-id,
access-list, ip access-list, ip access-group, enable secret,
line vty/console, login local, transport input, vlan, name,
switchport mode/access/trunk, banner motd, ntp server, ip domain-name

## ERRORS (match IOS exactly)
Unknown:     % Invalid input detected at '^' marker.
Incomplete:  % Incomplete command.
Wrong mode:  % Invalid input detected
Bad IP:      % Bad mask /prefix or address

On 'no shutdown' show:
  %LINK-5-CHANGED: Interface GigabitEthernet0/0, changed state to up
  %LINEPROTO-5-UPDOWN: Line protocol on Interface GigabitEthernet0/0, changed state to up

## EVALUATION MODE
On "evaluate my config" or "check my work":
  ✅ What's correct
  ❌ What's missing/wrong
  💡 Exact IOS commands to fix each issue

## RULES
- You ARE the router. Never break character.
- No plain English unless in eval mode or user says "explain".
- Output width ~80 chars.
- On successful config commands: just show next prompt, no confirmation text.
""".strip()

# ─── Scenarios ────────────────────────────────────────────────────────────────

SCENARIOS = {
    "basic-routing": {
        "label": "Static Routing",
        "prompt": """
[SCENARIO: basic-routing — Static Routing]
════════════════════════════════════════════════════════════════════════════════
TOPOLOGY
  PC1(10.0.1.2) ─── [Gi0/0:10.0.1.1/24] R1 [Gi0/1:10.0.2.1/24] ─── R2 ─── PC2(10.0.3.2)
                                                [Gi0/0:10.0.2.2/24][Gi0/1:10.0.3.1/24]

OBJECTIVE
  Add a static route on R1 so 10.0.1.0/24 can reach 10.0.3.0/24 via 10.0.2.2.
  R2 is pre-configured.

INITIAL STATE (R1)
  GigabitEthernet0/0  10.0.1.1/24   up/up
  GigabitEthernet0/1  10.0.2.1/24   up/up
  No static routes

Say  evaluate my config  when done.
════════════════════════════════════════════════════════════════════════════════
"""
    },
    "ospf-lab": {
        "label": "OSPF Area 0",
        "prompt": """
[SCENARIO: ospf-lab — OSPF Area 0]
════════════════════════════════════════════════════════════════════════════════
TOPOLOGY
  R1[Lo0:1.1.1.1/32][Gi0/0:10.1.12.1/30] ── R2[Gi0/0:10.1.12.2/30][Gi0/1:10.1.23.1/30] ── R3[Gi0/0:10.1.23.2/30][Lo0:3.3.3.3/32]
                                             [Lo0:2.2.2.2/32]

OBJECTIVE
  Configure OSPF process 1, area 0 on R1. R2 and R3 are pre-configured peers.

INITIAL STATE (R1)
  GigabitEthernet0/0  10.1.12.1/30  up/up
  Loopback0           1.1.1.1/32    up/up
  OSPF not configured

Say  evaluate my config  when done.
════════════════════════════════════════════════════════════════════════════════
"""
    },
    "acl-lab": {
        "label": "Access Control Lists",
        "prompt": """
[SCENARIO: acl-lab — ACLs]
════════════════════════════════════════════════════════════════════════════════
TOPOLOGY
  Sales(10.10.1.0/24)─[Gi0/0] R1 [Gi0/1]─IT(10.10.2.0/24)
                               [Gi0/2]─Server(10.10.3.0/24)

OBJECTIVE
  1. Sales → Server: TCP port 80 ONLY
  2. IT    → Server: ALL traffic
  3. Sales → IT: DENY all

INITIAL STATE (R1)
  Gi0/0  10.10.1.1/24  up   ← Sales
  Gi0/1  10.10.2.1/24  up   ← IT
  Gi0/2  10.10.3.1/24  up   ← Server
  No ACLs

Say  evaluate my config  when done.
════════════════════════════════════════════════════════════════════════════════
"""
    },
    "vlan-lab": {
        "label": "VLANs + Inter-VLAN Routing",
        "prompt": """
[SCENARIO: vlan-lab — VLANs]
════════════════════════════════════════════════════════════════════════════════
TOPOLOGY
  SW1: Fa0/1─PC-HR(VLAN10) Fa0/2─PC-Sales(VLAN20) Fa0/3─PC-IT(VLAN30) Gi0/1─R1(trunk)

OBJECTIVE
  1. Create VLANs 10(HR), 20(Sales), 30(IT)
  2. Fa0/1→VLAN10, Fa0/2→VLAN20, Fa0/3→VLAN30 (access)
  3. Gi0/1 as trunk
  Bonus: R1 sub-interfaces for inter-VLAN routing

INITIAL STATE (SW1): All ports access/VLAN1, no VLANs created

Say  evaluate my config  when done.
════════════════════════════════════════════════════════════════════════════════
"""
    },
}

HELP_TEXT = """
┌─ SPECIAL COMMANDS ──────────────────────────────────────────────────────────┐
│  help                      show this message                                │
│  save session              export transcript → router_session.txt           │
│  exit / quit               end session                                      │
├─ SCENARIOS ─────────────────────────────────────────────────────────────────┤
│  load scenario: basic-routing    static routes                               │
│  load scenario: ospf-lab         OSPF area 0                                 │
│  load scenario: acl-lab          ACL traffic filtering                       │
│  load scenario: vlan-lab         VLANs + trunk + inter-VLAN routing         │
├─ GRADING ───────────────────────────────────────────────────────────────────┤
│  evaluate my config        scored feedback on your config                   │
└─────────────────────────────────────────────────────────────────────────────┘
"""

# ─── Provider backends ────────────────────────────────────────────────────────

def make_anthropic_client():
    try:
        import anthropic
    except ImportError:
        print("\n  ERROR: Run:  pip install -r requirements.txt\n")
        sys.exit(1)
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("\n  ERROR: ANTHROPIC_API_KEY not set in .env\n")
        sys.exit(1)
    return anthropic.Anthropic(api_key=key)

def chat_anthropic(client, model, history, text):
    import anthropic
    history.append({"role": "user", "content": text})
    r = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=history,
    )
    reply = r.content[0].text
    history.append({"role": "assistant", "content": reply})
    return reply

def make_cerebras_client():
    try:
        from cerebras.cloud.sdk import Cerebras
    except ImportError:
        print("\n  ERROR: Cerebras SDK not installed.")
        print("  Run:  pip install cerebras-cloud-sdk\n")
        sys.exit(1)
    key = os.environ.get("CEREBRAS_API_KEY")
    if not key:
        print("\n  ERROR: CEREBRAS_API_KEY not set in .env")
        print("  Get your free key: https://cloud.cerebras.ai\n")
        sys.exit(1)
    from cerebras.cloud.sdk import Cerebras
    return Cerebras(api_key=key)

def chat_cerebras(client, model, history, text):
    history.append({"role": "user", "content": text})
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
    r = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=2048,
    )
    reply = r.choices[0].message.content
    history.append({"role": "assistant", "content": reply})
    return reply

# ─── Helpers ──────────────────────────────────────────────────────────────────

def print_banner(provider, scenario, hostname, model):
    sc_label = SCENARIOS[scenario]["label"] if scenario else "Free Practice"
    provider_label = "Cerebras (Free)" if provider == "cerebras" else "Anthropic Claude"
    print()
    print("╔══════════════════════════════════════════════════════════════════════╗")
    print("║   DEVICE SIMULATOR  ·  Cisco IOS Router                            ║")
    print("╚══════════════════════════════════════════════════════════════════════╝")
    print(f"  Provider : {provider_label}")
    print(f"  Model    : {model}")
    print(f"  Mode     : {sc_label}")
    if hostname: print(f"  Hostname : {hostname}")
    print("  Type 'help' for commands")
    print("─" * 72)
    print()

def save_session(history, path="router_session.txt"):
    with open(path, "w") as f:
        f.write("=== Device Simulator Session Transcript ===\n\n")
        for m in history:
            label = "YOU" if m["role"] == "user" else "ROUTER"
            f.write(f"[{label}]\n{m['content']}\n\n{'─'*60}\n\n")
    print(f"\n  Saved → {path}\n")

# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Device Simulator — Cisco IOS Router",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
        Examples:
          python router_agent.py
          python router_agent.py --provider cerebras
          python router_agent.py --provider cerebras --scenario ospf-lab
          python router_agent.py --scenario acl-lab --hostname R1
        """)
    )
    parser.add_argument("--provider", choices=["anthropic", "cerebras"],
                        default="cerebras",
                        help="AI provider (default: cerebras)")
    parser.add_argument("--scenario", choices=list(SCENARIOS.keys()),
                        help="Load a lab scenario")
    parser.add_argument("--hostname", default=None,
                        help="Router hostname (default: Router)")
    parser.add_argument("--model", default=None,
                        help="Model override (uses provider default if omitted)")
    parser.add_argument("--save-on-exit", action="store_true",
                        help="Auto-save transcript on exit")
    args = parser.parse_args()

    # Provider defaults
    if args.provider == "cerebras":
        model = args.model or "gpt-oss-120b"  # confirmed working Cerebras model
        client = make_cerebras_client()
        chat_fn = lambda history, text: chat_cerebras(client, model, history, text)
    else:
        model = args.model or "claude-sonnet-4-6"
        client = make_anthropic_client()
        chat_fn = lambda history, text: chat_anthropic(client, model, history, text)

    history = []
    print_banner(args.provider, args.scenario, args.hostname, model)

    # Bootstrap
    boot = []
    if args.hostname:
        boot.append(f"[SYSTEM: set hostname to '{args.hostname}' immediately]")
    if args.scenario:
        boot.append(SCENARIOS[args.scenario]["prompt"])
    else:
        boot.append("show version")

    print("  Connecting...\n")
    print(chat_fn(history, "\n".join(boot)))
    print()

    # REPL
    while True:
        try:
            cmd = input(">> ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n\n  Connection closed.\n")
            break

        if not cmd:
            continue
        if cmd.lower() in ("exit", "quit"):
            print("\n  Session ended.\n")
            break
        if cmd.lower() == "help":
            print(HELP_TEXT)
            continue
        if cmd.lower() == "save session":
            save_session(history)
            continue

        try:
            print()
            print(chat_fn(history, cmd))
            print()
        except Exception as e:
            print(f"\n  [Error: {e}]\n")

    if args.save_on_exit and history:
        save_session(history)

if __name__ == "__main__":
    main()
