import sys
import logging

from rag import answer_query, save_feedback

logging.basicConfig(
    level=logging.ERROR,
    format="%(levelname)s: %(message)s"
)

def main():

    question = " ".join(sys.argv[1:]).strip()

    if not question:
        raise SystemExit(
            'Usage: python ask.py "your question"'
        )

    try:
        r = answer_query(question)

    except ValueError as e:
        print(f"\nInvalid input: {e}")
        raise SystemExit(1)

    except Exception:
        logging.exception("Could not process your question")
        raise SystemExit(1)

    # Display answer
    print("\n" + r["answer"] + "\n")

    # Display retrieved recipes
    print("Recipes used:")

    if r["recipes"]:
        for _, title, _, _, _ in r["recipes"]:
            print(f"  - {title}")
    else:
        print("  No matching recipes found.")

    # Display usage information
    cost = (
        f"${r['cost']:.5f}"
        if r["cost"] is not None
        else "Unknown"
    )

    print(
        f"\n[{r['model']} | "
        f"{r['prompt_tokens']}+{r['response_tokens']} tokens | "
        f"{cost} | "
        f"{r['seconds']:.1f}s | "
        f"saved as conversation #{r['id']}]"
    )

    # Collect feedback
    rating = input(
        "\nHelpful? (y = yes, n = no, Enter = skip): "
    ).strip().lower()

    if rating in ("y", "n"):
        try:
            save_feedback(
                r["id"],
                1 if rating == "y" else -1
            )
            print("Feedback saved.")

        except Exception:
            logging.exception("Could not save feedback")

    elif rating == "":
        print("Feedback skipped.")

    else:
        print("Invalid feedback. Feedback skipped.")


if __name__ == "__main__":
    main()

###test: python3 ask.py "high protein vegetarian dinner with chickpeas"