"""Generate structured, AdSense-friendly Markdown articles across all 4 niches."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
from openai import AzureOpenAI
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from config import CATEGORIES, settings

SYSTEM_PROMPT = """You are a senior editorial writer and SEO strategist.
Write genuinely helpful, structured, practical guides with clear headings, actionable steps,
bullet lists, comparison tables where helpful, and an FAQ section.
Avoid fluff, generic AI clichés, and fabricated statistics.
Return ONLY valid JSON matching the requested schema."""


class GeneratedArticle(BaseModel):
    title: str = Field(..., description="Compelling SEO title (under 65 chars).")
    description: str = Field(..., description="Meta description (120-155 chars).")
    tags: list[str] = Field(default_factory=list)
    body_markdown: str = Field(..., description="Full article body in clean Markdown (800-1200 words), starting with ## sections.")


def _slugify(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")[:70] or "post"


def _call_azure(prompt: str) -> str:
    if not settings.azure_openai_endpoint or not settings.azure_openai_api_key:
        raise ValueError("Missing Azure OpenAI credentials")
    client = AzureOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version,
    )
    resp = client.chat.completions.create(
        model=settings.azure_openai_chat_deployment,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0.7,
    )
    return resp.choices[0].message.content or "{}"


def _call_gemini(prompt: str) -> str:
    if not settings.gemini_api_key:
        raise ValueError("Missing GEMINI_API_KEY")
    client = genai.Client(api_key=settings.gemini_api_key)
    candidates: list[str] = []
    for m in (settings.gemini_model, "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"):
        if m and m not in candidates:
            candidates.append(m)

    last_err: Exception | None = None
    for model_name in candidates:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    temperature=0.7,
                ),
            )
            return resp.text or "{}"
        except Exception as exc:
            last_err = exc
            if any(k in str(exc) for k in ("503", "UNAVAILABLE", "404", "429")):
                print(f"[generate_posts] {model_name} unavailable, trying next...")
                continue
            raise
    raise last_err or RuntimeError("All Gemini models failed")


def _generate_json(prompt: str, provider: str | None) -> GeneratedArticle:
    primary = (provider or settings.llm_provider).lower()
    order = [primary] + [p for p in ("azure", "gemini") if p != primary]
    last_err: Exception | None = None
    for p in order:
        try:
            raw = _call_azure(prompt) if p == "azure" else _call_gemini(prompt)
            return GeneratedArticle.model_validate(json.loads(raw))
        except Exception as exc:
            last_err = exc
            print(f"[generate_posts] Provider '{p}' failed ({exc}); trying fallback...")
    raise last_err or RuntimeError("All LLM providers failed.")


def generate_article(category_slug: str, existing_titles: list[str], provider: str | None) -> Path:
    cat = CATEGORIES[category_slug]
    avoid = "\n".join(f"- {t}" for t in existing_titles[-20:]) or "None"
    prompt = f"""Write an original, high-value evergreen guide for the category "{cat['name']}" ({cat['description']}).
Avoid duplicating these existing titles:
{avoid}

Return JSON with exact keys:
{{
  "title": "...",
  "description": "...",
  "tags": ["tag1", "tag2", "tag3"],
  "body_markdown": "..."
}}"""

    article = _generate_json(prompt, provider)
    slug = _slugify(article.title)
    out_path = settings.content_dir / category_slug / f"{slug}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tags_yaml = ", ".join(f'"{t}"' for t in article.tags[:6])
    frontmatter = (
        f"---\n"
        f'title: "{article.title.replace(chr(34), "")}"\n'
        f'description: "{article.description.replace(chr(34), "")}"\n'
        f"category: {category_slug}\n"
        f"date: {date.today().isoformat()}\n"
        f"tags: [{tags_yaml}]\n"
        f"---\n\n"
    )
    out_path.write_text(frontmatter + article.body_markdown.strip() + "\n", encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate AI blog posts across niches.")
    parser.add_argument("--per-category", type=int, default=1, help="Posts to generate per category.")
    parser.add_argument(
        "--category",
        choices=[*CATEGORIES.keys(), "all"],
        default="all",
        help="Target category or all.",
    )
    parser.add_argument("--provider", choices=["azure", "gemini"], default=None)
    args = parser.parse_args()

    targets = list(CATEGORIES.keys()) if args.category == "all" else [args.category]
    for cat_slug in targets:
        cat_dir = settings.content_dir / cat_slug
        existing = [p.stem.replace("-", " ") for p in cat_dir.glob("*.md")] if cat_dir.exists() else []
        for idx in range(args.per_category):
            print(f"[{cat_slug}] Generating post {idx + 1}/{args.per_category}...")
            path = generate_article(cat_slug, existing, args.provider)
            existing.append(path.stem.replace("-", " "))
            print(f"  Saved -> {path}")


if __name__ == "__main__":
    main()
