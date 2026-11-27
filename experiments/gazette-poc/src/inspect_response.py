
import re
from pathlib import Path


DATA_DIR = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "metadata"
)

HTML_FILE = DATA_DIR / "gazette_page.html"


def main():

    html = HTML_FILE.read_text(encoding="utf-8")

    print("=" * 60)
    print("Gazette Response Inspection")
    print("=" * 60)

    matches = list(
        re.finditer(
            r"gazette-content",
            html,
            flags=re.IGNORECASE
        )
    )

    print(f"Total occurrences: {len(matches)}")

    for index, match in enumerate(matches, start=1):

        start = max(0, match.start() - 200)
        end = min(len(html), match.end() + 350)

        context = html[start:end]

        print(f"\n--- Occurrence {index} ---")
        print(context)

        print("\nRaw representation:")
        print(repr(context))


if __name__ == "__main__":
    main()
