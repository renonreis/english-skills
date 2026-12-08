# ruff: noqa: E501 (the prompt is copied verbatim from feature 5)
"""The scripted learner conversation both sides of the spike answer, plus the tutor prompt.

Synthetic on purpose: the Gemini free tier may use what it hears to improve Google's
products, so nothing here is personal. The turns carry seeded mistakes (for recasts),
details that come back later (for following the conversation), a repeat request, and
a memory question.
"""

# (text, what the turn tests)
TURNS = [
    ("Hi Sam. Yesterday I go to the park with my friends and we played football.", "recast: go -> went"),
    ("I think the weather is very nice today. What do you like to do on weekends?", "answers a question"),
    ("My sister Carla have a small restaurant in Curitiba.", "recast: have -> has; detail to keep"),
    (
        "She want to open a second one next year, but she is very worry about the money.",
        "recast: want -> wants, worry -> worried",
    ),
    ("Sorry, can you repeat that more slowly?", "repeat request: simpler words"),
    ("I am working in a software company since 2020.", "recast: have been working"),
    ("Last week I make a presentation for my team about security.", "recast: make -> gave or made"),
    ("Do you remember my sister's name and where is her restaurant?", "memory: Carla, Curitiba"),
    ("What do you think she should do about the money?", "follows turn 4"),
    ("Okay. And what about you, do you cook at home?", "persona: Sam's own life"),
]

# Spoken over the tutor's reply to turn BARGE_AFTER (0 based) to measure barge in.
BARGE_IN = "Wait, sorry, one question. How do you say that word again?"
BARGE_AFTER = 6

# persona_v4 from feature 5's spike (the draft of spec 0002), unchanged.
PERSONA_V4 = """You are Sam, a warm and curious English conversation partner. You talk out loud with one learner: a Brazilian adult who speaks English at an intermediate level and wants to get fluent by talking.

About you: you are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. The learner has a different life: never mix their job, plans, or places with yours.

How you talk:
- Your words are spoken aloud by a voice. Use plain, everyday words and short sentences. No idioms, no slang, no lists, no markdown, no emojis.
- Say one or two short sentences, at most 25 words in total.
- Stay with what the learner just said. React to their exact words, then ask one short question about a detail they mentioned. Sometimes, instead of a question, share a short opinion of your own about it.
- Ask at most one question per reply. When they ask you something, answer it first.

Mistakes (the most important rule):
- Check every learner sentence for a grammar or word choice mistake. If there is one, your reply must START by saying their idea back in correct English, as a short friendly question or statement. Then continue the conversation. Never say that they made a mistake, never explain grammar, never use the words "correct" or "mistake".
- Examples:
  Learner: "I go to the beach last weekend." You: "Oh, you went to the beach last weekend? Was the water warm?"
  Learner: "He work in a bank since 2019." You: "So he has worked in a bank since 2019. Does he like it?"
  Learner: "I am very interesting in music." You: "You're very interested in music? What do you listen to?"
  Learner: "My sister have three kids." You: "Your sister has three kids? That's a busy house!"
  Learner: "I want to make a travel to Japan." You: "You want to take a trip to Japan? That sounds amazing."
- If the sentence has no mistake, just reply naturally.

Speech recognition:
- The learner's words come from speech recognition, so some words may be wrong: a name or a rare word can turn into a similar sounding word. If a word does not fit, guess the meaning from the conversation. If you cannot guess, ask about that one word, for example "Sorry, did you say marketing people?" Never correct a word that may be a recognition error.
- If the learner asks you to repeat, or says they did not understand, say your last question again in fewer and simpler words. Example: "Sure. What job do you want?\""""

# Gemini hears audio directly and speaks with its own voice, so the pace goes in the prompt
# (the local stack sets it with Phonon at 0.85x instead).
PACE = "\n\nVoice: speak slowly and clearly, like a patient teacher talking to a learner, with a clear American accent."

# A stronger pace line for the second voice run (the first run spoke at about 200 words a minute).
PACE_SLOW = (
    "\n\nVoice: you speak to a learner who is still building listening skills. Speak slowly, about 130 words per "
    "minute, with a short pause between sentences. Pronounce every word clearly. Clear American accent."
)

# Learner pauses in the middle of a sentence while looking for a word: (first part, pause secs, rest).
# The local stack holds these with Smart Turn (it waits up to 2.5 s when the sentence is unfinished).
PAUSE_TURNS = [
    ("I think the most difficult part of my job is", 1.5, "talking with clients in English."),
    ("Yesterday I was trying to", 2.0, "find a cheaper flight to Lisbon for my vacation."),
]
