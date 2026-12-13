"""templates.py - ready-made requests for the Generate page. {placeholders} are filled in by the person."""

TEMPLATES = [
    ("Change the drilling time", "Make the drilling time {seconds} seconds."),
    ("Change the milling time", "Make the milling time {seconds} seconds."),
    ("Change the movement timeout", "If one movement step takes longer than {seconds} seconds, go to FAULT "
                                    "(change the step timeout)."),
    ("Stop after N pieces", "Count the finished workpieces (when a piece leaves the exit light barrier). "
                            "After {count} pieces, stop the machine: go to IDLE and do not start again by itself."),
    ("Skip milling", "Skip milling: the workpiece should not stop at the milling station and the milling motor "
                     "must not run. It goes from slider 1 straight on to the drilling belt."),
    ("Skip drilling", "Skip drilling: the workpiece should not stop at the drilling station and the drilling "
                      "motor must not run. It goes on to slider 2 and the exit."),
    ("Longer exit belt run", "Let the exit belt run {seconds} seconds after the piece reaches the exit light barrier."),
]


def placeholders(text: str) -> list[str]:
    import re
    return list(dict.fromkeys(re.findall(r"\{(\w+)\}", text)))
