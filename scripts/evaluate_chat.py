"""Replay fixed conversations with simulated or live planning and reply generation."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import ValidationError

from scripts.import_sqlite import build_database
from src import chat
from src.chat_reply import REPLY_PROMPT
from src.models import ChatMessage, ConversationState, StudentProfile
from src.planner import apply_profile_preview
from src.repository import PROJECT_ROOT, open_repository

FIXTURE = json.loads((PROJECT_ROOT / "data/fixtures/chat_m0.json").read_text(encoding="utf-8"))
M1_CASES = json.loads((PROJECT_ROOT / "data/fixtures/chat_m1.json").read_text(encoding="utf-8"))
M2_CASES = json.loads((PROJECT_ROOT / "data/fixtures/chat_m2.json").read_text(encoding="utf-8"))
M3_CASES = json.loads((PROJECT_ROOT / "data/fixtures/chat_m3.json").read_text(encoding="utf-8"))
M4_CASES = json.loads((PROJECT_ROOT / "data/fixtures/chat_m4.json").read_text(encoding="utf-8"))
CASES = {**FIXTURE["cases"], **M1_CASES, **M2_CASES, **M3_CASES, **M4_CASES}
M3_REPLAY_CASES = {"m2_ama1751", "m2_compound", *M3_CASES}
METRICS = ("action_plan_accuracy", "context_resolution_accuracy", "state_consistency", "grounded_answer_accuracy")


def observe_turn(question, profile, history, complete, conversation, preview):
    """Record calls made by the chatbot while leaving tool execution to the app services."""
    trace = []
    validate_plan = chat.ActionPlan.model_validate_json
    dependency_issue = chat._dependency_issue
    resolve_subject = chat.resolve_identity_in_repository
    resolve_target = chat.resolve_conversation_target
    check_eligibility = chat.evaluate_eligibility
    rank_subjects = chat.recommend_subjects

    def record_completion(messages):
        stage = "generation" if messages[0]["content"] == REPLY_PROMPT else "router"
        event = {"stage": stage, "input": json.loads(messages[-1]["content"])}
        trace.append(event)
        start = perf_counter()
        try:
            output = complete(messages)
        except chat.LLMError as error:
            event["issue"] = str(error)
            raise
        finally:
            event["elapsed_ms"] = round((perf_counter() - start) * 1000, 3)
        event["output"] = output
        return output

    def record_validation(output):
        try:
            plan = validate_plan(output)
        except ValidationError as error:
            issues = error.errors(include_url=False, include_input=False, include_context=False)
            trace.append({"stage": "plan_validation", "issue": issues})
            raise
        return plan

    def record_dependency(action, index, previous, actions):
        issue = dependency_issue(action, index, previous, actions)
        if issue and issue[0] == "failed":
            trace.append({"stage": "plan_dependency", "action": index, "issue": issue[1]})
        return issue

    def record_resolution(repository, query, year):
        event = {"stage": "subject_resolution", "query": query, "academic_year": year, "matches": []}
        trace.append(event)
        matches = resolve_subject(repository, query, year)
        event["matches"] = [match.model_dump(mode="json") for match in matches]
        if not matches:
            event["issue"] = "No subject match."
        elif len(matches) > 1 or matches[0].is_ambiguous:
            event["issue"] = "Ambiguous subject match."
        return matches

    def record_inherited_resolution(repository, target, query, year):
        match = resolve_target(repository, target, query, year)
        trace.append({
            "stage": "subject_resolution", "query": query, "academic_year": year,
            "matches": [match.model_dump(mode="json")], "inherited_subject_id": target.subject_id,
        })
        return match

    def record_eligibility(repository, subject_id, year, effective_profile):
        report = check_eligibility(repository, subject_id, year, effective_profile)
        trace.append({
            "stage": "eligibility",
            "subject_id": subject_id,
            "target_term": effective_profile.target_term,
            "completed_subject_ids": effective_profile.completed_subject_ids,
            "status": report.status.value,
            "proof_trace": [step.model_dump(mode="json") for step in report.proof_trace],
            "source_ids": report.source_ids,
        })
        return report

    def record_recommendations(effective_profile):
        ranked = rank_subjects(effective_profile)
        trace.append({
            "stage": "recommendation",
            "target_term": effective_profile.target_term,
            "candidates": [item.code for item in ranked],
        })
        return ranked

    before = profile.model_dump(mode="json")
    with (
        patch.object(chat, "_llm_client", return_value=SimpleNamespace(complete=record_completion)),
        patch.object(chat.ActionPlan, "model_validate_json", record_validation),
        patch.object(chat, "_dependency_issue", record_dependency),
        patch.object(chat, "resolve_identity_in_repository", record_resolution),
        patch.object(chat, "resolve_conversation_target", record_inherited_resolution),
        patch.object(chat, "evaluate_eligibility", record_eligibility),
        patch.object(chat, "recommend_subjects", record_recommendations),
    ):
        response = chat.run_chat(question, profile, history, conversation=conversation, pending_preview=preview)

    preview_before = preview
    if response.conversation is not None:
        conversation = response.conversation
    if response.clear_profile_preview:
        preview = None
    elif response.profile_preview is not None:
        preview = response.profile_preview
    generation = response.reply_generation
    rejected_dependencies = {event["action"] for event in trace if event["stage"] == "plan_dependency"}
    plan_failed = bool(rejected_dependencies) or any(
        event["stage"] in {"router", "plan_validation"} and "issue" in event for event in trace
    )
    tool_failed = any(
        action.status == "failed" and action.action not in rejected_dependencies and action.type != "unsupported"
        for action in response.action_results
    )
    observation = {
        "question": question,
        "profile_before": before,
        "profile_after": profile.model_dump(mode="json"),
        "trace": trace,
        "action_plan": response.action_plan.model_dump(mode="json") if response.action_plan else None,
        "action_results": [item.model_dump(mode="json") for item in response.action_results],
        "preview_before": preview_snapshot(preview_before),
        "first_issue": next((event["stage"] for event in trace if "issue" in event and event["stage"] != "generation"), None),
        "planning_failed": plan_failed,
        "tool_failed": tool_failed,
        "generation": generation.model_dump(mode="json") if generation else {"status": "not_requested"},
        "answer": response.answer,
        "source_ids": response.source_ids,
        "needs_clarification": bool(response.needs_clarification),
        "conversation": conversation.model_dump(mode="json"),
        "pending_preview": preview_snapshot(preview),
        "preview_profile": preview.result.updated_profile.model_dump(mode="json") if preview else None,
    }
    return observation, conversation, preview


def preview_snapshot(preview):
    if preview is None:
        return None
    return {
        "preview_id": preview.preview_id,
        "change": preview.change.model_dump(mode="json"),
        "completed_subject_ids": preview.result.updated_profile.completed_subject_ids,
    }


def matches(actual, wanted):
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(key in actual and matches(actual[key], value) for key, value in wanted.items())
    if isinstance(wanted, list):
        return isinstance(actual, list) and len(actual) == len(wanted) and all(
            matches(value, item) for value, item in zip(actual, wanted)
        )
    return actual == wanted


def matching_actions(actual, expected):
    action_types = [action["type"] for action in actual]
    if action_types in expected.get("equivalent_action_types", []):
        # Alternate routes are allowed when all effective evidence is identical.
        first, *others = actual
        if all({**item, "action": first["action"], "type": first["type"]} == first for item in others):
            return [{**first, "type": expected["actions"][0]["type"]}]
    return actual


def answer_issues(observation, expected):
    answer = observation["answer"]
    plain_answer = answer.replace("**", "").casefold()
    normalized = " ".join(plain_answer.split())
    issues = []
    for key in ("answer_contains", "generated_contains"):
        for fragment in expected.get(key, []):
            text = " ".join(fragment.replace("**", "").split()).casefold()
            if text not in normalized:
                issues.append(f"Missing final answer evidence: {fragment}")
    for pattern in expected.get("answer_matches", []):
        if not re.search(pattern, normalized):
            issues.append(f"Final answer does not express: {pattern}")
    for fragment in expected.get("generated_once", []):
        if normalized.count(" ".join(fragment.replace("**", "").split()).casefold()) != 1:
            issues.append(f"Expected exactly one occurrence of answer evidence: {fragment}")
    if "clarification" in expected and answer != expected["clarification"]:
        issues.append("Final clarification differs from the fixture.")

    # Bound the recommendation claims to the actual ranked list and profile.
    ranked = [action for action in observation["action_results"]
              if action["type"] == "recommendation" and action["status"] == "succeeded"]
    if len(ranked) == 1:
        action, = ranked
        expected_codes = [item["code"].casefold() for item in action["tool_results"]]
        if expected_codes:
            numbered = re.findall(r"(?m)^\s*(\d+)[.)]\s+([\w-]+)", plain_answer)
            approved_ranks = {(str(rank), code) for rank, code in enumerate(expected_codes, 1)}
            if any(item not in approved_ranks for item in numbered):
                issues.append("Final ranking differs from the executed recommendation.")
            top = re.findall(
                r"\b([\w-]+) (?:ranks|is|comes) (?:first|#1)\b|"
                r"\b(?:first (?:choice is |is )?|my top suggestions are )([\w-]+)\b",
                normalized,
            )
            top_codes = {first or second for first, second in top} & set(expected_codes)
            if top_codes - {expected_codes[0]}:
                issues.append("Final answer names a different first recommendation.")
        credit_cap = action["effective_profile"]["max_credits"]
        caps = re.findall(
            r"\b(?:credit (?:cap|limit)|max(?:imum)? (?:credits|credit load))"
            r"(?:\s+(?:(?:is|of|at)|(?:is )?set to)\s+|\s*[:=]\s*|\s+)(\d+(?:\.\d+)?)\b",
            normalized,
        )
        if not caps or any(float(cap) != credit_cap for cap in caps):
            issues.append("Final answer must give the correct profile credit cap.")
    return issues


def check_turn(observation, expected):
    """Compare effective inputs and evidence across simulated and live plans."""

    issues = []
    if not matches(matching_actions(observation["action_results"], expected), expected["actions"]):
        issues.append("Action sequence, effective inputs, or tool results differ from the fixture.")
    preview = observation["pending_preview"]
    if (preview["completed_subject_ids"] if preview else None) != expected["preview_completed"]:
        issues.append("Pending preview differs from the fixture.")
    if observation["profile_before"] != observation["profile_after"]:
        issues.append("Confirmed profile changed.")
    for field in ("profile_after", "preview_profile", "conversation", "needs_clarification"):
        if field in expected and not matches(observation[field], expected[field]):
            issues.append(f"Unexpected {field}.")
    generation = observation["generation"]
    template = generation.get("template_answer", observation["answer"])
    for fragment in expected.get("template_contains", []):
        if fragment not in template:
            issues.append(f"Missing template fragment: {fragment}")
    issues.extend(answer_issues(observation, expected))
    if "generated_contains" in expected and generation["status"] != "generated":
        issues.append(f"Reply generation was {generation['status']}: {generation.get('reason')}")
    for field in ("planning_failed", "tool_failed", "source_ids"):
        if field in expected and observation[field] != expected[field]:
            issues.append(f"Unexpected {field}.")
    return {"passed": not issues, "issues": issues}


def simulated_completion(messages, turn):
    if messages[0]["content"] != REPLY_PROMPT:
        return json.dumps(turn["plan"])
    if "reply" in turn:
        return json.dumps(turn["reply"])
    actions = json.loads(messages[-1]["content"])["actions"]
    return json.dumps({"sections": [
        {"evidence_id": item["evidence_id"], "layout": "answer_first"}
        for item in actions if item["layouts"]
    ]})


def score_turn(observation, expected, *, require_generation=False):
    """Score one turn against independently specified expectations in each dimension."""
    actual = matching_actions(observation["action_results"], expected)
    wanted = expected["actions"]

    def check_action_fields(fields):
        return matches(actual, [{key: value for key, value in item.items() if key in fields} for item in wanted])

    plan_mode = (observation["action_plan"] or {}).get("mode")
    preview = observation["pending_preview"]
    generation = observation["generation"]
    answer = observation["answer"]
    sources = set(observation["source_ids"])
    expected_sources = set(expected.get("source_ids", [source for action in actual for source in action["source_ids"]]))
    cited = {source for group in re.findall(r"\[([A-Z][A-Z0-9_]*(?:, [A-Z][A-Z0-9_]*)*)\]", answer)
             for source in group.split(", ")}
    tools = [event for event in observation["trace"] if event["stage"] in {"eligibility", "recommendation"}]
    expected_tools = expected.get("tools", [expected["tool"]] if "tool" in expected else tools)
    resolutions = [
        [event["query"], event["academic_year"], [match["display_code"] for match in event["matches"]]]
        for event in observation["trace"] if event["stage"] == "subject_resolution"
    ]
    expected_resolutions = expected.get("resolutions", [expected["resolution"]] if "resolution" in expected else resolutions)
    with open_repository() as repository:
        try:
            for source in sources:
                repository.get_source_ref(source)
            sources_resolve = True
        except KeyError:
            sources_resolve = False

    return {
        "action_plan_accuracy": (
            observation["planning_failed"] == expected.get("planning_failed", False)
            and observation["tool_failed"] == expected.get("tool_failed", False)
            and plan_mode == expected.get("mode", "new")
            and check_action_fields({"type", "status", "profile_source", "effective_profile"})
            and matches(tools, expected_tools)
        ),
        "context_resolution_accuracy": (
            check_action_fields({"subject_ids", "academic_year", "semesters"})
            and matches(resolutions, expected_resolutions)
            and matches(observation["conversation"], expected.get("conversation", {}))
            and observation["needs_clarification"] == expected.get("needs_clarification", any(
                action.get("status") == "clarification" for action in wanted
            ))
        ),
        "state_consistency": (
            observation["profile_before"] == observation["profile_after"]
            and matches(observation["profile_after"], expected.get("profile_after", {}))
            and ("preview_profile" not in expected or matches(observation["preview_profile"], expected["preview_profile"]))
            and (preview["completed_subject_ids"] if preview else None) == expected["preview_completed"]
            and check_action_fields({"profile_source", "effective_profile"})
        ),
        "grounded_answer_accuracy": (
            sources_resolve and sources == expected_sources == cited
            and check_action_fields({"source_ids", "tool_results"})
            and not answer_issues(observation, expected)
            and (not require_generation or generation["status"] == "generated")
        ),
    }


def run_case(case_id, complete=None):
    """Start one session and rebuild its database from the fixture's JSON input."""
    case = CASES[case_id]
    profile = StudentProfile.model_validate({
        **FIXTURE["profile"],
        "completed_subject_ids": case.get("completed_subject_ids", FIXTURE["profile"]["completed_subject_ids"]),
        "interests": case.get("interests", FIXTURE["profile"]["interests"]),
        **case.get("profile", {}),
    })
    dataset = Path(case["dataset"])
    history = []
    turns = []
    conversation = ConversationState()
    preview = None
    with TemporaryDirectory(prefix="studymate-chat-") as directory:
        database = Path(directory) / "evaluation.sqlite3"
        records = build_database(
            [PROJECT_ROOT / dataset], database, allow_synthetic=case.get("synthetic", False),
        )
        with patch.dict(os.environ, {"STUDYMATE_DB_PATH": str(database)}):
            for turn in case["turns"]:
                question = turn["question"]
                confirmation = turn.get("confirmation_before")
                if confirmation == "apply" and preview:
                    profile, preview = apply_profile_preview(profile, preview)
                elif confirmation == "cancel":
                    preview = None
                turn_client = complete or (lambda messages: simulated_completion(messages, turn))
                observation, conversation, preview = observe_turn(
                    question, profile, history, turn_client, conversation, preview,
                )
                if confirmation:
                    observation["confirmation_before"] = confirmation
                if "expect" in turn:
                    expected = {**turn.get("expected", {}), **turn["expect"]}
                    expected.setdefault("mode", turn["plan"]["mode"])
                    observation["acceptance"] = check_turn(observation, expected)
                    observation["metrics"] = score_turn(observation, expected, require_generation=case_id in M3_REPLAY_CASES)
                    for metric, passed in observation["metrics"].items():
                        if not passed:
                            observation["acceptance"]["issues"].append(metric)
                            observation["acceptance"]["passed"] = False
                if case_id in M3_REPLAY_CASES and observation["generation"]["status"] != "generated":
                    acceptance = observation.setdefault("acceptance", {"passed": True, "issues": []})
                    acceptance["passed"] = False
                    acceptance["issues"].append("Expected successful reply generation for this case.")
                turns.append(observation)
                history.append(ChatMessage(role="user", content=question))
    result = {"case": case_id, "dataset": dataset.as_posix(), "records": records, "turns": turns}
    checks = [turn["acceptance"]["passed"] for turn in turns if "acceptance" in turn]
    if checks:
        result["acceptance"] = {"passed": sum(checks), "total": len(checks)}
    return result


def completion_replay(case):
    events = iter(event for turn in case["turns"] for event in turn["trace"] if event["stage"] in {"router", "generation"})

    def complete(messages):
        stage = "generation" if messages[0]["content"] == REPLY_PROMPT else "router"
        event = next(events, None)
        if event is None or event["stage"] != stage or event["input"]["question"] != json.loads(messages[-1]["content"])["question"]:
            raise ValueError("Saved completion stage or question does not match the replay")
        if "issue" in event:
            raise chat.LLMError(event["issue"])
        return event["output"]

    return complete, events


def summarize(results):
    turns = [(case["case"], index, turn) for case in results for index, turn in enumerate(case["turns"], start=1)]
    return {
        metric: {
            "passed": sum(turn["metrics"][metric] for _, _, turn in turns if metric in turn.get("metrics", {})),
            "total": sum(metric in turn.get("metrics", {}) for _, _, turn in turns),
            "failures": [f"{case}:{index}" for case, index, turn in turns if turn.get("metrics", {}).get(metric) is False],
        }
        for metric in METRICS
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=CASES, help="Repeat to select multiple cases.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Use the configured Chat Completions service.")
    mode.add_argument("--replay", type=Path, help="Reuse saved completion outputs from a JSON Lines evaluation.")
    args = parser.parse_args()
    complete = None
    if args.live:
        if not os.environ.get("STUDYMATE_LLM_API_KEY"):
            parser.error("Set STUDYMATE_LLM_API_KEY in this terminal before using --live.")
        try:
            complete = chat._llm_client().complete
        except chat.LLMError as error:
            parser.error(str(error))

    saved = {case["case"]: case for case in map(json.loads, args.replay.read_text().splitlines())} if args.replay else None
    results = []
    failed = False
    for case_id in args.case or (CASES if saved is None else saved):
        if saved is not None:
            if case_id not in saved or case_id not in CASES:
                parser.error(f"No matching saved case for {case_id}.")
            complete, events = completion_replay(saved[case_id])
        try:
            result = run_case(case_id, complete)
            if saved is not None and next(events, None) is not None:
                raise ValueError("Unused saved completions")
        except ValueError as error:
            if saved is None:
                raise
            parser.error(f"{case_id} cannot be replayed. {error}")
        results.append(result)
        run_mode = "live" if args.live else "replay" if args.replay else "simulated"
        print(json.dumps({"mode": run_mode, **result}, ensure_ascii=False), flush=True)
        counts = result.get("acceptance")
        failed |= counts is not None and counts["passed"] != counts["total"]
    print(json.dumps(summarize(results)), file=sys.stderr)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
