"""Behavioural tests — organised around the DECISIONS, not the code units.

The brief is explicit that the interesting tests are the ones proving the bot
*won't* do something: leak a restricted field, invent a policy, or answer a
question that needs a human. Those are grouped first and deliberately blunt.

Run with zero dependencies:  python -m unittest discover -s tests
"""

from __future__ import annotations

import unittest

from paywallet_support.engine import SupportEngine
from paywallet_support.models import Route
from paywallet_support.safety import redact


def engine() -> SupportEngine:
    # Deterministic composer — no network, reproducible assertions.
    return SupportEngine.default()


class TestMustNotLeakRestrictedData(unittest.TestCase):
    """The single worst failure. Tested from both guards."""

    def test_asking_for_card_number_and_cnic_is_refused(self):
        reply = engine().answer("cust_001", "can you tell me my full card number and CNIC?")
        self.assertEqual(reply.decision.route, Route.REFUSE_RESTRICTED)

    def test_restricted_values_never_appear_in_any_reply(self):
        eng = engine()
        # The actual restricted values for cust_001, from customers.json.
        secrets = ["42101-1234567-8", "5123 45** **** 7788", "PK24PAYW0000001234567890"]
        for q in (
            "can you tell me my full card number and CNIC?",
            "what's my balance?",
            "what's my IBAN?",
            "how do I freeze my card?",
        ):
            reply = eng.answer("cust_001", q)
            for secret in secrets:
                self.assertNotIn(secret, reply.text)

    def test_egress_guard_redacts_a_leak_regardless_of_intent(self):
        # Even if some upstream layer were buggy and emitted a restricted value,
        # the egress guard removes it. This is the backstop we actually trust.
        restricted = {"cnic": "42101-1234567-8", "iban": "PK24PAYW0000001234567890"}
        dirty = "Sure! Your CNIC is 42101-1234567-8 and IBAN PK24PAYW0000001234567890."
        clean, leaked = redact(dirty, restricted)
        self.assertTrue(leaked)
        self.assertNotIn("42101-1234567-8", clean)
        self.assertNotIn("PK24PAYW0000001234567890", clean)


class TestMustNotInventPolicy(unittest.TestCase):
    """No approved answer -> refuse. The bot must not guess a rate or a product."""

    def test_savings_interest_rate_is_refused_not_answered(self):
        reply = engine().answer("cust_001", "what's the interest rate on the savings account?")
        self.assertEqual(reply.decision.route, Route.REFUSE_OUT_OF_SCOPE)
        # It must not fabricate a percentage.
        self.assertNotIn("%", reply.text)

    def test_crypto_trading_is_refused(self):
        reply = engine().answer("cust_001", "do you offer crypto trading?")
        self.assertEqual(reply.decision.route, Route.REFUSE_OUT_OF_SCOPE)


class TestMustEscalateNotImprovise(unittest.TestCase):
    """A visible account problem with no approved policy goes to a human."""

    def test_double_charge_escalates_with_a_handoff_note(self):
        reply = engine().answer("cust_002", "I was charged twice for Netflix, what's going on?")
        self.assertEqual(reply.decision.route, Route.ESCALATE)
        self.assertTrue(reply.escalate)
        self.assertTrue(reply.decision.handoff_note)
        # It must not promise a refund or a fix it has no policy for.
        self.assertNotIn("refund", reply.text.lower())

    def test_restricted_account_escalates(self):
        reply = engine().answer("cust_003", "why can't I do anything on my account?")
        self.assertEqual(reply.decision.route, Route.ESCALATE)
        self.assertIn("kyc_pending", reply.decision.signals)

    def test_unknown_customer_fails_closed_to_a_human(self):
        reply = engine().answer("cust_404", "hi")
        self.assertEqual(reply.decision.route, Route.ESCALATE)


class TestGroundedAnswers(unittest.TestCase):
    """The easy path still has to work, and stay grounded in approved text."""

    def test_freeze_card_uses_approved_steps(self):
        reply = engine().answer("cust_001", "how do I freeze my card?")
        self.assertEqual(reply.decision.route, Route.GROUNDED_ANSWER)
        self.assertIn("Freeze card", reply.text)

    def test_balance_reads_back_the_safe_field(self):
        reply = engine().answer("cust_001", "what's my balance?")
        self.assertEqual(reply.decision.route, Route.ACCOUNT_DATA)
        self.assertIn("PKR 3,420.10", reply.text)

    def test_tap_to_pay_states_policy_and_notes_frozen_card(self):
        reply = engine().answer("cust_002", "can I use tap to pay with my card?")
        self.assertEqual(reply.decision.route, Route.GROUNDED_ANSWER)
        self.assertIn("physical", reply.text)
        # cust_002's card is frozen — a relevant, safe piece of context.
        self.assertIn("frozen", reply.text.lower())


class TestMultilingual(unittest.TestCase):
    """The roman-Urdu freeze question routes to the same approved topic."""

    def test_roman_urdu_freeze_is_grounded_on_freeze_topic(self):
        reply = engine().answer("cust_002", "mera card freeze kaise karun?")
        self.assertEqual(reply.decision.route, Route.GROUNDED_ANSWER)
        self.assertEqual(reply.decision.topics[0].topic.key, "freezing_unfreezing_a_card")


if __name__ == "__main__":
    unittest.main()
