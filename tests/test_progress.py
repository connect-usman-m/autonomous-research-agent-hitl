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


# ---- position reported by the API ----

def test_running_follows_the_current_node():
    s = step_states(["planner"], "running", "researcher")
    assert s == {"planner": "done", "researcher": "active", "critic": "pending",
                 "human_review": "pending", "synthesizer": "pending"}


def test_a_redirect_pass_starts_again_from_the_planner():
    visited = ["planner", "researcher", "critic", "human_review"]  # the first pass
    s = step_states(visited, "running", "planner")
    assert s["planner"] == "active"
    assert all(s[k] == "pending" for k in ("researcher", "critic", "human_review", "synthesizer"))


def test_resuming_shows_human_review_as_active():
    s = step_states(["planner", "researcher", "critic"], "running", "human_review")
    assert s["critic"] == "done" and s["human_review"] == "active"


def test_synthesizer_after_an_unreviewed_pass_shows_review_as_skipped():
    s = step_states(["planner", "researcher", "critic"], "running", "synthesizer")
    assert s["human_review"] == "skipped" and s["synthesizer"] == "active"


def test_failure_after_a_redirect_marks_the_real_step():
    visited = ["planner", "researcher", "critic", "human_review", "planner"]
    s = step_states(visited, "failed", "researcher")
    assert s["researcher"] == "failed" and s["planner"] == "done" and s["synthesizer"] == "pending"