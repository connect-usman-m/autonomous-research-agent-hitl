from ui.components.progress import step_states


def test_completed_without_review_marks_it_skipped():
    s = step_states(["planner", "researcher", "critic", "synthesizer"], "completed")
    assert s["human_review"] == "skipped"
    assert s["synthesizer"] == "done"


def test_completed_with_review_marks_it_done():
    s = step_states(["planner", "researcher", "critic", "human_review", "synthesizer"], "completed")
    assert s["human_review"] == "done"


def test_awaiting_review_waits_even_after_a_previous_review():
    s = step_states(["planner", "researcher", "critic", "human_review"], "awaiting_review")
    assert s["human_review"] == "waiting"
    assert s["synthesizer"] == "pending"


def test_running_activates_next_step_and_skips_review():
    s = step_states({"planner", "researcher", "critic"}, "running")
    assert s["synthesizer"] == "active"
    assert s["human_review"] == "pending"


def test_failed_marks_the_step_that_broke():
    s = step_states(["planner"], "failed")
    assert s["researcher"] == "failed"
