"""Ask one English question from the command line."""

import argparse
import sqlite3

from src.chat import run_chat
from src.models import AssessmentPreferences, StudentProfile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="English question about a subject")
    parser.add_argument(
        "--target-term", default="2026/27-S2",
        help="Profile target term for defaulting the academic year (default: %(default)s)",
    )
    args = parser.parse_args()
    profile = StudentProfile(
        programme_id="AMA_APPLIED_MATH",
        intake_year="2025/26",
        target_term=args.target_term,
        completed_subject_ids=[],
        selected_subject_ids=[],
        max_credits=15,
        interests=[],
        assessment_preferences=AssessmentPreferences(prefer_project_based=False, avoid_final_exam=False),
    )
    try:
        result = run_chat(args.question, profile, [])
    except sqlite3.Error as error:
        parser.exit(1, f"Could not query the CoursePilot database. {error}\n")
    print(result.answer)


if __name__ == "__main__":
    main()
