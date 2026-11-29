import json
import unittest

from antik_remote.voice.dialog import Dialog, describe
from antik_remote.voice.intents import Intent


class FakeModel:
    def __init__(self, answer: str):
        self.answer = answer
        self.calls = 0

    def generate(self, prompt: str) -> str:
        self.calls += 1
        return self.answer


class DialogTests(unittest.TestCase):
    def test_parser_command_runs_immediately_without_model(self):
        model = FakeModel("{}")
        outcome = Dialog(model).handle("Stlm zvuk")
        self.assertEqual((outcome.kind, outcome.intent), ("execute", Intent("set_muted", {"muted": True})))
        self.assertEqual(model.calls, 0)

    def test_model_proposal_is_asked_not_executed(self):
        model = FakeModel(json.dumps({"intent": "set_volume", "args": {"volume": 30}}))
        dialog = Dialog(model)
        outcome = dialog.handle("Nastal hlasitosť na tej ceď")
        self.assertEqual(outcome.kind, "ask")
        self.assertEqual(outcome.speech, "Chceš, aby som nastavil hlasitosť na 30?")
        self.assertEqual(dialog.pending, Intent("set_volume", {"volume": 30}))

    def test_yes_executes_the_pending_proposal(self):
        model = FakeModel(json.dumps({"intent": "stop", "args": {}}))
        dialog = Dialog(model)
        dialog.handle("Nebudem to už počúvať")
        outcome = dialog.handle("áno")
        self.assertEqual((outcome.kind, outcome.intent), ("execute", Intent("stop", {})))
        self.assertIsNone(dialog.pending)

    def test_no_cancels_and_clears_the_proposal(self):
        model = FakeModel(json.dumps({"intent": "stop", "args": {}}))
        dialog = Dialog(model)
        dialog.handle("Nebudem to už počúvať")
        outcome = dialog.handle("nie")
        self.assertEqual(outcome.kind, "cancelled")
        self.assertIsNone(dialog.pending)

    def test_other_speech_drops_the_proposal_and_is_parsed_fresh(self):
        model = FakeModel(json.dumps({"intent": "stop", "args": {}}))
        dialog = Dialog(model)
        dialog.handle("Nebudem to už počúvať")
        outcome = dialog.handle("Zvýš hlasitosť")
        self.assertEqual((outcome.kind, outcome.intent), ("execute", Intent("change_volume", {"delta": 10})))
        self.assertIsNone(dialog.pending)

    def test_yes_without_a_proposal_is_unknown(self):
        self.assertEqual(Dialog(FakeModel("{}")).handle("áno").kind, "unknown")

    def test_long_dialogue_never_reaches_the_model(self):
        model = FakeModel(json.dumps({"intent": "stop", "args": {}}))
        outcome = Dialog(model).handle("Tak sa uvidíme zajtra večer pri obede v meste")
        self.assertEqual(outcome.kind, "unknown")
        self.assertEqual(model.calls, 0)

    def test_invalid_model_output_is_unknown(self):
        outcome = Dialog(FakeModel("not json")).handle("Nestal plasitosť na tej ceď")
        self.assertEqual(outcome.kind, "unknown")

    def test_no_model_means_unknown(self):
        self.assertEqual(Dialog(None).handle("Nestal plasitosť na tej ceď").kind, "unknown")

    def test_questions_are_in_slovak_for_each_intent(self):
        self.assertEqual(describe(Intent("change_volume", {"delta": -10})), "Chceš, aby som znížil hlasitosť o 10?")
        self.assertEqual(describe(Intent("set_timer", {"minutes": 15.0})), "Chceš, aby som vypol o 15 minút?")
        self.assertEqual(describe(Intent("play", {"channel": "Markíza"})), "Chceš, aby som prepol na Markíza?")


if __name__ == "__main__":
    unittest.main()
