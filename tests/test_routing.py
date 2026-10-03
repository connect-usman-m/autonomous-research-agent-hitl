from research_agent.graph.routing import route_after_critic, route_after_human


def test_critic_routes_to_human_when_flagged():
    assert route_after_critic({"needs_human": True}) == "human_review"


def test_critic_routes_to_synthesizer_when_confident():
    assert route_after_critic({"needs_human": False}) == "synthesizer"


def test_human_redirect_loops_back_to_the_planner():
    assert route_after_human({"human_decision": "redirect"}) == "planner"


def test_human_approve_goes_to_synthesizer():
    assert route_after_human({"human_decision": "approve"}) == "synthesizer"
    assert route_after_human({}) == "synthesizer"