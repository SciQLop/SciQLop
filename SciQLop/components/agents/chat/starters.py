"""What an empty conversation offers to ask, from what is on screen."""
from __future__ import annotations

from typing import Iterable, List, NamedTuple, Optional

from .suggestions import Suggestion

_MOST = 4

# (kind of the thing it is about, text): the first thing of that kind on screen takes the place of {}.
_ABOUT_THE_SCREEN = (
    ("event", "Describe what happens during {}"),
    ("panel", "Explain what {} shows"),
    ("time range", "Which other data could help to understand {}?"),
    ("notebook", "Explain what {} does"),
)
_ALWAYS = (
    "Plot the magnetic field and the plasma moments of MMS1",
    "Which data does SciQLop have from Solar Orbiter?",
    "Create a catalogue and show me how to add events to it",
    "Write a notebook that loads a product and computes its spectrum",
)


class Starter(NamedTuple):
    text: str
    suggestion: Optional[Suggestion] = None

    def naming(self, mark: str) -> str:
        return self.text.replace("{}", mark)

    @property
    def label(self) -> str:
        return self.naming(self.suggestion.mark if self.suggestion else "")


def starters(on_screen: Iterable[Suggestion]) -> List[Starter]:
    first = {suggestion.kind: suggestion for suggestion in reversed(list(on_screen))}
    fitting = [Starter(text, first[kind]) for kind, text in _ABOUT_THE_SCREEN if kind in first]
    return [*fitting, *map(Starter, _ALWAYS)][:_MOST]
