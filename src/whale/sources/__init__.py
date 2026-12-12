"""Importing this package registers every branch. Add a new branch = add a module + import it here."""
from . import countries, energy, fred, history, industry, markets, moods, news_rss, people, sec_edgar, trade  # noqa: F401

# Branches planned but not built yet (shown in `tree` so the map stays honest).
PLANNED = {
    "earnings": "earnings call dates & surprises",
    "gdelt": "GDELT global news / events (tone per company & country)",
    "insiders": "Form 4 insider buys/sells parsed into amounts",
    "europe": "European reports (ESEF / SIX Swiss Exchange)",
}
