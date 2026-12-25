from dataclasses import dataclass
from typing import Callable, Any

TargetResolver = Callable[[Any, dict], object | None]
CompletionResolver = Callable[[Any, dict], object | None]
StepAction = Callable[[Any, dict], object | None]


@dataclass(frozen=True)
class TourStep:
    """One coach mark.

    `resolver(main_window, context)` returns the widget to spotlight, or a
    `(widget, local QRect)` pair to spotlight part of it. No resolver means
    a centered tip without spotlight; a step whose target is missing or
    hidden is skipped. `completion(main_window, context)` returns a Signal,
    or a `(Signal, predicate)` pair, whose firing advances the tour and
    stores the signal's payload in `context[step_id]`. Next always works;
    with `perform(main_window, context)` it also does what the step asks,
    for a user who only reads, and what that returns goes in the context.
    `also_lit` resolvers name other widgets to keep clear of the dimming,
    such as the panel a product is dragged onto.
    """
    step_id: str
    title: str
    body: str
    resolver: TargetResolver | None = None
    completion: CompletionResolver | None = None
    also_lit: tuple[TargetResolver, ...] = ()
    perform: StepAction | None = None


@dataclass(frozen=True)
class Tour:
    id: str
    title: str
    description: str
    steps: list[TourStep]

    def __post_init__(self):
        if not self.steps:
            raise ValueError(f"Tour {self.id!r} has no steps")
        step_ids = [step.step_id for step in self.steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError(f"Tour {self.id!r} has duplicate step_id values: {step_ids}")
