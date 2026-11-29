# SmartStack Hub — User Guide

This guide explains how to manage, update, and publish articles on **SmartStack Hub** without needing to touch complex code.

**Live Site:** https://jkdev101.github.io/niche-blog-factory/  
**GitHub Repo:** https://github.com/jkdev101/niche-blog-factory

---

## 1. How Automatic Daily Publishing Works
Your site publishes new articles **automatically every day at `09:00 UTC`** using GitHub Actions (`.github/workflows/daily-publish.yml`):
1. Generates 1 new article per category (4 articles/day).
2. Commits the new Markdown files into `content/`.
3. Rebuilds the HTML site and deploys it to GitHub Pages.

You don't need to leave your computer on—everything runs in the cloud for **\$0/month**.

---

## 2. How to Publish New Articles Manually (On Demand)

### Option A: From GitHub (No Terminal Needed)
1. Go to your repository on GitHub → click the **Actions** tab.
2. Select **Daily AI Publish & Deploy to GitHub Pages** on the left.
3. Click **Run workflow** → choose how many posts per category (`0` = rebuild & deploy only, `1` = 1 new post per category) → click **Run workflow**.

### Option B: From Your Computer (PowerShell)
1. Open PowerShell in `C:\Users\Jk\Desktop\projects\niche-blog-factory`.
2. Run the generator:
   ```powershell
   # Generate 1 post for all 4 categories
   .venv\Scripts\python.exe generate_posts.py --per-category 1

   # Or generate 2 posts for a single category
   .venv\Scripts\python.exe generate_posts.py --category ai-tools --per-category 2
   ```
3. Rebuild the static site locally to preview:
   ```powershell
   .venv\Scripts\python.exe build.py
   ```
4. Open **GitHub Desktop**, review the new files in `content/`, write a short commit message, and click **Commit to main** → **Push origin**.

---

## 3. How to Write or Edit an Article Yourself
All articles live as `.md` (Markdown) files inside `content/<category>/`:
- `content/ai-tools/`
- `content/personal-finance/`
- `content/tech-tutorials/`
- `content/e-commerce/`

To edit an existing post, open its `.md` file in any text editor or VS Code, edit the text, and push via GitHub Desktop.

To add a brand-new post manually, create a `.md` file (e.g. `content/ai-tools/my-new-guide.md`) with this header at the top:
```markdown
---
title: "Your Article Title Here"
description: "A 120-155 character summary for Google search results."
category: ai-tools
date: 2026-11-29
tags: ["ai", "productivity", "automation"]
---

## First Section Heading

Write your article content here in Markdown...
```

---

## 4. How to Update Affiliate Links
1. Open `config.py` and scroll to `AFFILIATE_CTAS`.
2. For each category (`ai-tools`, `personal-finance`, `tech-tutorials`, `e-commerce`), replace `"url": "#affiliate-..."` with your real affiliate link and customize `"title"`, `"description"`, and `"button_text"`.
3. Save the file and push via **GitHub Desktop**.

---

## 5. How to Enable Google AdSense
1. Apply to Google AdSense with your site URL once you have 15–20+ articles.
2. Copy your Client ID (format: `ca-pub-xxxxxxxxxxxxxxxx`).
3. On GitHub, go to **Settings → Secrets and variables → Actions → Variables** tab → **New repository variable**:
   - **Name:** `ADSENSE_CLIENT_ID`
   - **Value:** `ca-pub-xxxxxxxxxxxxxxxx`
4. Trigger **Run workflow** in the **Actions** tab (with `per_category: 0` to deploy immediately).

---

## 6. Related Docs
- [Future Growth & Monetization Plan](future-monetization-plan.md)
- [Developer Guide](developer-guide.md)
