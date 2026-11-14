"""Build single-action responses for the existing chat regression scenarios."""

import json


def single_action(kind, *subjects, **parameters):
    if kind == "hypothetical_eligibility":
        kind = "eligibility"
        parameters["profile"] = {
            "kind": "hypothetical", "add_completed": parameters.pop("completed_subjects"),
        }
    action = {"type": kind, **parameters}
    if kind in {"propose_completed", "correct_completed_proposal", "propose_remove_completed"}:
        if subjects:
            action["subject"], = subjects
    elif subjects:
        action["subjects"] = subjects
    return json.dumps({"mode": "new", "actions": [action]})


def continue_task(**updates):
    return json.dumps({"mode": "continue", "updates": updates})
