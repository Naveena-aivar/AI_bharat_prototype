#!/usr/bin/env python3
"""
Quick test for DB + rule engine. Run from backend: python -m scripts.test_rule_engine
"""

import os
import sys

_backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend)

from dotenv import load_dotenv
load_dotenv(os.path.join(_backend, ".env"))
load_dotenv(os.path.join(_backend, ".env.local"), override=True)

def main():
    domain = "healthcare"
    print(f"1. Required attributes for domain '{domain}':")
    try:
        from db.queries import get_required_attributes_for_domain
        attrs = get_required_attributes_for_domain(domain)
        print("   ", attrs)
    except Exception as e:
        print("   ERROR:", e)
        return

    print(f"\n2. Schemes + rules for domain '{domain}':")
    try:
        from db.queries import get_schemes_and_rules_for_domain
        schemes_rules = get_schemes_and_rules_for_domain(domain)
        for scheme, rules in schemes_rules:
            print(f"   - {scheme['name']}: {len(rules)} rules")
    except Exception as e:
        print("   ERROR:", e)
        return

    print("\n3. Rule engine: evaluate sample user_profile")
    sample_profile = {
        "state": "Tamil Nadu",
        "age": 50,
        "mobility": "restricted",
        "accident": False,
        "location": "Tamil Nadu",
        "annual_income": 100000,
        "disability": True,
        "pregnant": False,
        "family_type": "BPL",
        "deliveries": 1,
    }
    try:
        from rules import evaluate_domain
        results = evaluate_domain(domain, sample_profile)
        for r in results:
            status = "ELIGIBLE" if r.eligible else "NOT ELIGIBLE"
            reason = f" ({r.reason})" if r.reason else ""
            print(f"   - {r.scheme_name}: {status}{reason}")
    except Exception as e:
        print("   ERROR:", e)
        import traceback
        traceback.print_exc()

    print("\nDone.")

if __name__ == "__main__":
    main()
