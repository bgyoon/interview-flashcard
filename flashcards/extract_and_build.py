#!/usr/bin/env python3
"""Extract Q&A from legacy flashcard HTML files into flashcards.csv,
and optionally rebuild index.html from flashcards.csv.
"""

import csv
import json
import os
import re
import sys
from collections import Counter

DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(DIR, "flashcards.csv")
HTML_PATH = os.path.join(DIR, "index.html")

SOURCE_FILES = [
    "mistral_python_pair_programming_flashcards.html",
    "pytorch_mle_interview_flashcards.html",
    "mistral_ml_interview_flashcards.html",
    "mistral-interview-flashcards.html",
    "minimal_flashcards.html",
]

CATEGORIES = ["Python", "PyTorch", "ML Theory", "ML Engineering"]


def extract_json_array(path):
    txt = open(path, encoding="utf-8").read()
    m = re.search(r"const\s+(?:cards|CARDS)\s*=\s*", txt)
    if not m:
        raise ValueError(f"Could not find cards/CARDS array in {path}")
    arr, _ = json.JSONDecoder().raw_decode(txt, m.end())
    return arr


def categorize(source, raw_topic, question):
    q_low = question.lower()

    if source == "pytorch_mle_interview_flashcards.html":
        return "PyTorch"

    if source == "minimal_flashcards.html":
        return "ML Engineering"

    if source == "mistral_python_pair_programming_flashcards.html":
        cat, _, _ = raw_topic.partition(" :: ")
        if cat in ("Python", "Engineering", "Collaboration"):
            return "Python"
        if cat == "ML-specific Python":
            if any(k in q_low for k in ("data leakage", "per-batch accuracy")):
                return "ML Theory"
            return "PyTorch"
        return "Python"

    if source == "mistral_ml_interview_flashcards.html":
        if raw_topic.startswith("A ·"):
            return "PyTorch"
        if raw_topic.startswith("G ·"):
            if "transformer block" in q_low:
                return "PyTorch"
            return "Python"
        if raw_topic.startswith("I ·"):
            if "view()" in q_low or "strides, contiguity" in q_low:
                return "PyTorch"
            return "ML Theory"
        if raw_topic.startswith(("B ·", "F ·")):
            return "ML Theory"
        if raw_topic.startswith("D ·"):
            if "gpu" in q_low or "streaming data" in q_low:
                return "ML Engineering"
            return "ML Theory"
        if raw_topic.startswith(("C ·", "E ·", "H ·", "J ·", "K ·")):
            return "ML Engineering"
        return "ML Engineering"

    if source == "mistral-interview-flashcards.html":
        if raw_topic == "Python":
            return "Python"
        if raw_topic == "Fundamentals":
            if "tensor dimensions" in q_low:
                return "PyTorch"
            return "ML Theory"
        if raw_topic in ("Transformers", "Research & behavior"):
            return "ML Theory"
        if raw_topic == "Training":
            if any(k in q_low for k in ("loss trains", "adamw")):
                return "ML Theory"
            return "ML Engineering"
        if raw_topic in ("RAG & applications", "GPU & efficiency"):
            return "ML Engineering"
        return "ML Engineering"

    return "ML Engineering"


def clean_topic(raw_topic):
    # Strip leading section letter like "A · " or "Python :: "
    t = re.sub(r"^[A-Z]\s*·\s*", "", raw_topic).strip()
    if " :: " in t:
        t = t.split(" :: ", 1)[1].strip()
    return t


def extract_all():
    seen = {}  # normalized question -> card dict
    order = []

    for fname in SOURCE_FILES:
        path = os.path.join(DIR, fname)
        if not os.path.exists(path):
            continue
        arr = extract_json_array(path)
        for c in arr:
            q = (c.get("front") or c.get("q") or c.get("question") or "").strip()
            a = (c.get("back") or c.get("a") or c.get("answer") or "").strip()
            code = (c.get("code") or "").strip()
            note = (c.get("note") or "").strip()

            cat_raw = c.get("category", "")
            top_raw = c.get("topic") or c.get("tag") or c.get("section") or ""
            raw_topic = f"{cat_raw} :: {top_raw}" if (cat_raw and top_raw) else (top_raw or cat_raw)

            category = categorize(fname, raw_topic, q)
            topic = clean_topic(raw_topic)

            key = re.sub(r"\s+", " ", q.lower())
            card = {
                "category": category,
                "topic": topic,
                "question": q,
                "answer": a,
                "code": code,
                "note": note,
                "source": fname,
            }

            if key in seen:
                # Keep the richer answer
                if len(a) > len(seen[key]["answer"]):
                    seen[key] = card
            else:
                seen[key] = card
                order.append(key)

    # Sort by category order, preserving relative order within each category
    cat_rank = {c: i for i, c in enumerate(CATEGORIES)}
    cards = [seen[k] for k in order]
    cards.sort(key=lambda c: cat_rank.get(c["category"], 99))

    for idx, c in enumerate(cards, start=1):
        c["id"] = f"q{idx:03d}"

    return cards


def write_csv(cards, path=CSV_PATH):
    fieldnames = ["id", "category", "topic", "question", "answer", "code", "note", "source"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for c in cards:
            writer.writerow({k: c.get(k, "") for k in fieldnames})


def read_csv(path=CSV_PATH):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def update_html_embedded_data(cards, html_path=HTML_PATH):
    if not os.path.exists(html_path):
        return
    txt = open(html_path, encoding="utf-8").read()
    marker_start = "/*__CARDS_DATA_START__*/"
    marker_end = "/*__CARDS_DATA_END__*/"
    if marker_start not in txt or marker_end not in txt:
        raise ValueError(f"Markers not found in {html_path}")
    payload = json.dumps(cards, ensure_ascii=False)
    # Escape </script> if it ever appears inside JSON
    payload = payload.replace("</", "<\\/")
    new_txt = re.sub(
        re.escape(marker_start) + r".*?" + re.escape(marker_end),
        lambda _: f"{marker_start}{payload}{marker_end}",
        txt,
        flags=re.S,
    )
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(new_txt)


def main():
    if "--from-csv" in sys.argv:
        cards = read_csv()
        update_html_embedded_data(cards)
        print(f"Updated {HTML_PATH} from {CSV_PATH} ({len(cards)} cards).")
        return

    cards = extract_all()
    write_csv(cards)
    counts = Counter(c["category"] for c in cards)
    print(f"Wrote {len(cards)} unique cards to {CSV_PATH}:")
    for cat in CATEGORIES:
        print(f"  {cat:16s}: {counts[cat]}")
    if os.path.exists(HTML_PATH):
        update_html_embedded_data(cards)
        print(f"Updated embedded data in {HTML_PATH}.")


if __name__ == "__main__":
    main()
