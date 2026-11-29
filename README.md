# Niche Blog Factory (AI Tools, Finance, Tech, E-Commerce)

A static multi-niche blog & resource site designed for **Google AdSense + Affiliate monetization** with **\$0/month hosting** on **GitHub Pages** or **Cloudflare Pages**.

## Features
- **4 High-CPM Categories:** `ai-tools`, `personal-finance`, `tech-tutorials`, `e-commerce`
- **AdSense-Ready Structure:** Includes `About`, `Privacy Policy`, `Contact`, `sitemap.xml`, `robots.txt`, `ads.txt`, and configurable AdSense ad slots.
- **Resilient AI Generator (`generate_posts.py`):** Uses **Azure OpenAI** with automatic fallback to **Google Gemini** (`gemini-3.8-flash` → `3.6-flash` → `3.5-flash` → `3.1-flash-lite`).
- **Fast Python Static Builder (`build.py`):** Compiles Markdown posts in `content/` into a clean, responsive static site in `dist/`.
- **Free Daily Auto-Publish (`.github/workflows/daily-publish.yml`):** Generates new posts via GitHub Actions and deploys to GitHub Pages for \$0/month.

## Quick Start
```powershell
cd C:\Users\Jk\Desktop\projects\niche-blog-factory
C:\Users\Jk\AppData\Local\Programs\Python\Python312\python.exe -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env

# Build the static site into dist/
python build.py

# Generate new AI articles (e.g. 2 per category)
python generate_posts.py --per-category 2
python build.py
```
