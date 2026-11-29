# SmartStack Hub — Developer Documentation

Technical architecture, configuration, and build/deployment pipeline for `niche-blog-factory`.

---

## 1. Tech Stack & Dependencies
- **Runtime:** Python 3.12 (`.venv` locally, `actions/setup-python@v5` in CI)
- **Dependencies** (`requirements.txt`):
  - `openai` — Azure OpenAI client (`AzureOpenAI`)
  - `google-genai` — Google Gemini SDK (`genai.Client`)
  - `python-dotenv` — Loads `.env` into environment variables
  - `pydantic` — Validates structured JSON output from LLMs (`GeneratedArticle`)
  - `Markdown` — Compiles Markdown bodies to HTML (`tables`, `fenced_code`)
  - `PyYAML` — Parses YAML frontmatter from `.md` posts

---

## 2. Project Structure
```text
niche-blog-factory/
├── .github/workflows/
│   └── daily-publish.yml     # Scheduled daily generation + GitHub Pages deploy
├── content/                  # Source Markdown articles organized by category slug
│   ├── ai-tools/
│   ├── personal-finance/
│   ├── tech-tutorials/
│   └── e-commerce/
├── docs/                     # Project documentation (user, dev, monetization)
├── dist/                     # Compiled static HTML output (gitignored, built by build.py)
├── build.py                  # Static site generator (HTML, CSS, sitemap, robots, ads.txt)
├── config.py                 # Categories, affiliate CTAs, and Settings dataclass
├── generate_posts.py         # AI article generator with provider/model fallback
├── .env                      # Local secrets/config (gitignored)
├── .env.example              # Template for environment variables
└── requirements.txt          # Python dependencies
```

---

## 3. Configuration (`config.py`)
`config.py` loads `.env` via `load_dotenv()` and exposes:
- `CATEGORIES`: `dict[str, dict[str, str]]` mapping each category slug (`ai-tools`, `personal-finance`, `tech-tutorials`, `e-commerce`) to its display `name` and `description`.
- `AFFILIATE_CTAS`: `dict[str, dict[str, str]]` mapping each category slug to `badge`, `title`, `description`, `button_text`, and `url`.
- `Settings` (frozen dataclass):
  - `site_name` (`SITE_NAME`, default `"SmartStack Hub"`)
  - `site_url` (`SITE_URL`, trailing slash stripped)
  - `base_path` (`BASE_PATH`, resolved via `_resolve_base_path()`—uses `BASE_PATH` if set, otherwise extracts the path from `SITE_URL`)
  - `adsense_client_id` (`ADSENSE_CLIENT_ID`)
  - `llm_provider` (`LLM_PROVIDER`, `"azure"` or `"gemini"`)
  - Azure & Gemini credentials/models (`AZURE_OPENAI_*`, `GEMINI_API_KEY`, `GEMINI_MODEL`)

---

## 4. AI Article Generator (`generate_posts.py`)
### CLI Interface
```bash
python generate_posts.py [--per-category N] [--category SLUG|all] [--provider azure|gemini]
```

### Provider & Fallback Architecture
1. `_generate_json(prompt, provider)` orders providers starting with `provider or settings.llm_provider`, then appends the alternate provider (`azure` ↔ `gemini`).
2. **Gemini (`_call_gemini`)**:
   - Iterates through `[settings.gemini_model, "gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"]`.
   - Requests `response_mime_type="application/json"`.
   - Retries the next model on `503`, `UNAVAILABLE`, `404`, or `429`.
3. **Azure OpenAI (`_call_azure`)**:
   - Uses `response_format={"type": "json_object"}` against `settings.azure_openai_chat_deployment`.
4. **Validation & Output**:
   - Parses JSON and validates against `GeneratedArticle` (`title`, `description`, `tags`, `body_markdown`).
   - Passes the last 20 existing post titles in the category to avoid duplicates.
   - Slugifies the title (`_slugify`, max 70 chars) and writes YAML frontmatter + Markdown to `content/<category>/<slug>.md`.

---

## 5. Static Site Builder (`build.py`)
`build_site()` cleans and recreates `dist/`, parses all `content/<category>/*.md` files into `Post` dataclasses, sorts by `date_str` descending, and writes:
- `dist/index.html` — Home page with category cards and latest 12 posts
- `dist/<category>/index.html` — Category archive pages
- `dist/<category>/<slug>/index.html` — Article pages with reading time, optional AdSense slots (`.ad-slot`), `_affiliate_cta(p.category)` block (`.cta-box`), and tags
- `dist/about/index.html`, `dist/privacy-policy/index.html`, `dist/contact/index.html` — Static compliance pages
- `dist/sitemap.xml` & `dist/robots.txt` — Generated using `settings.site_url`
- `dist/ads.txt` — Generated only when `settings.adsense_client_id` is non-empty

### Subpath Routing (`_url`)
All internal `href` attributes use `_url(path)`, which prepends `settings.base_path` (e.g., `/niche-blog-factory`). This ensures links work on GitHub Pages project URLs (`https://<user>.github.io/<repo>/`) as well as root custom domains (`BASE_PATH=""`).

---

## 6. CI/CD Pipeline (`.github/workflows/daily-publish.yml`)
- **Triggers:** `schedule` (`0 9 * * *` UTC) and `workflow_dispatch` (with `per_category` input, default `"1"`).
- **Permissions:** `contents: write`, `pages: write`, `id-token: write`.
- **Job Steps (`build_and_deploy`):**
  1. Checkout & install `requirements.txt` on Python 3.12.
  2. Run `generate_posts.py` (`LLM_PROVIDER: gemini`, with `GEMINI_API_KEY` + Azure fallback secrets).
  3. Commit & push any new files in `content/` using `github-actions[bot]`.
  4. Run `actions/configure-pages@v5` (`id: pages`) to obtain `steps.pages.outputs.base_url`.
  5. Run `build.py` with `SITE_NAME`, `SITE_URL`, and `ADSENSE_CLIENT_ID` from `vars` / `pages` output.
  6. Upload `dist/` via `actions/upload-pages-artifact@v3` and deploy via `actions/deploy-pages@v4`.
