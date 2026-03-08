"""
Quick test for dialog state and manager: domain → slot filling → rule engine.
Run from backend: python -m scripts.test_dialog_manager
Requires DATABASE_URL and DB with schemes/scheme_rules.
"""

import os
import sys

_backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend)
os.chdir(_backend)

from dotenv import load_dotenv
load_dotenv()
load_dotenv(".env.local", override=True)

from dialog import next_action, get_state, clear_state

SESSION = "test-session-1"


def main():
    clear_state(SESSION)
    print("=== 1. No domain → ask_domain ===")
    r = next_action(SESSION, "Hello")
    print(f"  action={r.action} text={r.text[:60]}...")
    assert r.action == "ask_domain"

    print("\n=== 2. Say 'healthcare' → ask first slot ===")
    r = next_action(SESSION, "healthcare")
    print(f"  action={r.action} text={r.text[:80]}...")
    assert r.action == "ask_slot"
    state = get_state(SESSION)
    print(f"  domain={state.get('domain')} pending={state.get('pending_attributes')}")

    print("\n=== 3. Answer first slot (e.g. age 25) ===")
    r = next_action(SESSION, "25")
    print(f"  action={r.action} text={r.text[:80]}...")
    state = get_state(SESSION)
    print(f"  user_profile={state.get('user_profile')} pending={state.get('pending_attributes')}")

    # Keep answering until result (or handoff)
    while r.action == "ask_slot":
        # Simulate generic answers
        if "income" in r.text.lower() or "வருமான" in r.text:
            msg = "50000"
        elif "yes" in r.text.lower() or "no" in r.text.lower() or "ஆம்" in r.text or "இல்லை" in r.text:
            msg = "no"
        else:
            msg = "30"  # age or number
        print(f"\n  → reply: {msg}")
        r = next_action(SESSION, msg)
        print(f"  action={r.action} text={r.text[:120]}...")

    if r.action == "result":
        print("\n=== Result (eligibility) ===")
        print(r.text)
    else:
        print("\n=== Handoff or other ===")
        print(r.text)

    clear_state(SESSION)
    print("\nDone.")


if __name__ == "__main__":
    main()
