from random import sample


def shuffle_quiz_options(quiz: dict | None) -> dict | None:
    """Shuffle display positions while preserving the keys used for grading."""
    if quiz is None or quiz.get("type") != "multiple_choice":
        return quiz

    options = quiz.get("options")
    if not options:
        return quiz
    return {**quiz, "options": sample(options, k=len(options))}
