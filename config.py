"""Configuration and category definitions for Niche Blog Factory."""

from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()


def _resolve_base_path(site_url: str) -> str:
    raw = os.getenv("BASE_PATH")
    if raw is None:
        raw = urlparse(site_url).path
    cleaned = "/" + raw.strip("/") if raw.strip("/") else ""
    return cleaned

CATEGORIES: dict[str, dict[str, str]] = {
    "ai-tools": {
        "name": "AI Tools",
        "description": "Practical AI software reviews, automation workflows, and productivity comparisons.",
    },
    "personal-finance": {
        "name": "Personal Finance",
        "description": "Smart budgeting, side-income strategies, investing basics, and money systems.",
    },
    "tech-tutorials": {
        "name": "Tech Tutorials",
        "description": "Step-by-step developer guides, cloud setups, and no-code/low-code tutorials.",
    },
    "e-commerce": {
        "name": "E-Commerce",
        "description": "Online store growth, conversion optimization, product research, and digital sales.",
    },
}


AFFILIATE_CTAS: dict[str, dict[str, str]] = {
    "ai-tools": {
        "badge": "Recommended Tool",
        "title": "Build & Automate Faster with Our Top AI Stack",
        "description": "Compare the top AI writing, coding, and workflow automation tools we test and recommend.",
        "button_text": "Explore Top AI Tools",
        "url": "#affiliate-ai-tools",
    },
    "personal-finance": {
        "badge": "Featured Resource",
        "title": "Automate Your Savings & Budget Tracking",
        "description": "See our favorite high-yield accounts and zero-based budgeting apps for building consistent wealth.",
        "button_text": "View Recommended Apps",
        "url": "#affiliate-personal-finance",
    },
    "tech-tutorials": {
        "badge": "Developer Pick",
        "title": "Deploy Cloud Projects Without the Overhead",
        "description": "Get started with developer-friendly hosting, managed databases, and CI/CD starter credits.",
        "button_text": "Check Hosting Deals",
        "url": "#affiliate-tech-tutorials",
    },
    "e-commerce": {
        "badge": "Store Growth",
        "title": "Launch & Scale Your Online Storefront",
        "description": "Discover high-converting store themes, email automation, and product research tools.",
        "button_text": "See E-Commerce Stack",
        "url": "#affiliate-e-commerce",
    },
}

_DEFAULT_SITE_URL = os.getenv("SITE_URL", "https://example.github.io/niche-blog-factory").rstrip("/")


@dataclass(frozen=True)
class Settings:
    site_name: str = os.getenv("SITE_NAME", "SmartStack Hub")
    site_url: str = _DEFAULT_SITE_URL
    base_path: str = _resolve_base_path(_DEFAULT_SITE_URL)
    adsense_client_id: str = os.getenv("ADSENSE_CLIENT_ID", "")

    llm_provider: str = os.getenv("LLM_PROVIDER", "azure").lower()
    azure_openai_endpoint: str = os.getenv("AZURE_OPENAI_ENDPOINT", "")
    azure_openai_api_key: str = os.getenv("AZURE_OPENAI_API_KEY", "")
    azure_openai_api_version: str = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
    azure_openai_chat_deployment: str = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4o")

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

    content_dir: Path = Path("content")
    dist_dir: Path = Path("dist")


settings = Settings()
