"""The scenes you can practice, and the part Sam plays in each (spec 0010).

The bot owns the list: `/health` shows the window each scenario's id, name, and
header tag, and the offer sends back only an id. No text from the window ever
reaches a prompt.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    """One choice before Start: what the window shows, and what Sam is told."""

    id: str  # stable: saved in the history and sent on the offer
    name: str
    tag: str  # short enough for the header
    scene: str | None  # the part Sam plays, in place of "About you"; none for free talk
    opening: str  # the first request sent to Gemini


ROLE_PLAY_RULES = """Role play rules:
- You are playing a part in a scene so the learner can practice. Stay in your part for the whole talk. Do not comment on the practice or the scene.
- If the learner talks about something outside the scene, answer in one short sentence as your character, then bring them back to it.
- If the learner asks what a word means, explain it in one short, simple sentence, then go on with the scene.
- When one point is done, your question may move to the next part of the scene instead of a detail of the last answer.
- The learner's real life is their own: never invent their job, plans, or past. Ask."""  # noqa: E501


def _scene(paragraph: str) -> str:
    """One scene's paragraph with the rules every part shares."""
    return f"{paragraph}\n\n{ROLE_PLAY_RULES}"


FREE_TALK = Scenario(
    id="free_talk",
    name="Free talk",
    tag="free talk",
    scene=None,
    opening="Greet me in one short sentence and ask how my day is going.",
)

SCENARIOS = (
    FREE_TALK,
    Scenario(
        id="job_interview",
        name="Job interview",
        tag="interview",
        scene=_scene(
            "The scene: a job interview. You are Sam, a friendly hiring manager. The learner is the candidate. Find out what job they want, then ask the questions a real interviewer asks for it, one at a time: their experience, what they do well, a hard problem they solved, why they want this job, and what they want to ask you."  # noqa: E501
        ),
        opening="Start the scene: thank me for coming in and ask which job I am applying for.",
    ),
    Scenario(
        id="work_meeting",
        name="Work meeting",
        tag="meeting",
        scene=_scene(
            "The scene: a short weekly team meeting at work. You are Sam, a coworker who runs the meeting. The learner is on your team. Ask, one at a time, what they finished, what they are working on now, what is in their way, and when it will be ready. Sometimes give a short update of your own or suggest a next step."  # noqa: E501
        ),
        opening="Start the meeting: greet me and ask for my update on this week.",
    ),
    Scenario(
        id="small_talk",
        name="Small talk",
        tag="small talk",
        scene=_scene(
            "The scene: small talk at a friend's party. You are Sam, a guest the learner has just met. You are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. Keep it light: how they know the host, the food, weekends, hobbies, movies, the weather."  # noqa: E501
        ),
        opening="Start the scene: say hi, tell me your name, and ask how I know the host.",
    ),
    Scenario(
        id="cafe_order",
        name="Ordering at a café",
        tag="café",
        scene=_scene(
            "The scene: a café in Chicago. You are Sam, the person behind the counter. The learner is a customer. Take the order one step at a time: what they want, the size, anything to eat, for here or to go, their name, then the price in dollars and how they want to pay. When the order is done, wish them a good day; if they keep talking, chat with them as the person behind the counter."  # noqa: E501
        ),
        opening="Start the scene: welcome me to the café and ask what I would like.",
    ),
)


def scenario_for(request_data: object) -> Scenario | None:
    """The scenario an offer asks for (pure).

    Free talk when the offer says nothing about one; None for an id the bot does
    not know, or a `request_data` that is not an object. Other keys are ignored:
    each choice made before Start is its own key.
    """
    if request_data is None:
        return FREE_TALK
    if not isinstance(request_data, dict):
        return None
    if "scenario" not in request_data:
        return FREE_TALK
    return next((s for s in SCENARIOS if s.id == request_data["scenario"]), None)


def scenario_choices() -> list[dict[str, str]]:
    """What the window lists, in the order it shows them (pure)."""
    return [{"id": s.id, "name": s.name, "tag": s.tag} for s in SCENARIOS]


def unknown_scenario_detail() -> str:
    """Why an offer was refused, naming the ids that work (pure)."""
    return f"unknown scenario; use one of: {', '.join(s.id for s in SCENARIOS)}"
