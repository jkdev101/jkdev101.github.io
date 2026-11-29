# Bug Report — 29 Nov 2026 (`bug29Nov2026`)

Summary of all bugs identified and fixed in `niche-blog-factory` on **2026-11-29**, including why each issue matters, its root cause, and the implemented solution.

---

## Bug 1: Missing HTTP Timeouts on LLM API Clients
- **File:** `generate_posts.py` (`_call_azure`, `_call_gemini`)
- **Why:** During testing, an unresponsive model (`gemini-3.8-flash`) caused `generate_posts.py` to hang for 30+ minutes without failing or falling back, which would also stall GitHub Actions runs.
- **Root Cause:** Neither `AzureOpenAI(...)` nor `genai.Client(...)` had a request timeout configured, leaving HTTP calls to wait indefinitely on stalled connections.
- **Solution Implemented:** Added `timeout=60.0` (seconds) to `AzureOpenAI(...)` and `http_options=types.HttpOptions(timeout=60_000)` (milliseconds) to `genai.Client(...)` so stalled requests fail cleanly and trigger the provider/model fallback.

---

## Bug 2: Markdown-Fenced JSON Breaks `json.loads()`
- **File:** `generate_posts.py` (`_generate_json`, `_parse_json_payload`)
- **Why:** LLMs occasionally wrap JSON output in Markdown code fences (` ```json ... ``` `), causing `json.loads()` to raise `JSONDecodeError` and wastefully fail over to the backup provider.
- **Root Cause:** `_generate_json()` passed raw model output directly to `json.loads(raw)` without stripping Markdown code fences.
- **Solution Implemented:** Added `_parse_json_payload(raw)` to strip leading/trailing ` ```json ` / ` ``` ` fences before calling `json.loads()`.

---

## Bug 3: Unsafe Manual YAML Frontmatter Formatting
- **File:** `generate_posts.py` (`generate_article`)
- **Why:** If an LLM-generated `title`, `description`, or `tags` entry contained colons, quotes, backslashes, or newlines, `build.py` could fail to parse the post's YAML frontmatter.
- **Root Cause:** `generate_article()` built YAML frontmatter via raw f-string interpolation and only stripped `"` characters, leaving other YAML-special characters unescaped.
- **Solution Implemented:** Replaced manual string formatting with `yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)` so all frontmatter fields are properly escaped.

---

## Bug 4: Silent Post Overwrite on Slug Collision
- **File:** `generate_posts.py` (`generate_article`)
- **Why:** If two generated articles produced the same `_slugify(article.title)` output, the newer article would silently overwrite the existing Markdown file.
- **Root Cause:** `out_path = settings.content_dir / category_slug / f"{slug}.md"` was written directly without checking whether the file already existed.
- **Solution Implemented:** Added a `while out_path.exists():` loop that appends `-2`, `-3`, etc. to `base_slug` until a unique filename is found.

---

## Bug 5: Unavailable Default Gemini Model
- **File:** `config.py` (`Settings.gemini_model`)
- **Why:** Every run without an explicit `GEMINI_MODEL` override attempted `gemini-3.8-flash` first, hit an unavailable error, and had to fall back to `gemini-3.6-flash`.
- **Root Cause:** `Settings.gemini_model` defaulted to `"gemini-3.8-flash"`, which was unavailable on the configured Gemini API endpoint.
- **Solution Implemented:** Updated the default in `config.py` (and `.env`) to `"gemini-3.6-flash"` while keeping fallback models intact.

---

## Bug 6: String `tags` Value Splits into Characters
- **File:** `build.py` (`_parse_post`)
- **Why:** If a manually written Markdown post specified `tags: ai` (a string) instead of `tags: ["ai"]` (a list), the post page rendered individual letters (`#a`, `#i`) as badges.
- **Root Cause:** `[str(t) for t in (meta.get("tags") or [])]` iterated over any non-empty value, including `str`.
- **Solution Implemented:** Added an `isinstance(raw_tags, list)` check so string values become `[str(raw_tags)]` instead of splitting character-by-character.

---

## Bug 7: Broken Internal Links on GitHub Pages Subpath
- **Files:** `config.py` (`_resolve_base_path`, `Settings.base_path`), `build.py` (`_url`)
- **Why:** Deploying to a GitHub Pages project URL (`https://jkdev101.github.io/niche-blog-factory/`) broke navigation, category, and article links because they pointed to `/ai-tools/` instead of `/niche-blog-factory/ai-tools/`.
- **Root Cause:** `build.py` hardcoded root-relative `href="/..."` paths without accounting for a subpath prefix.
- **Solution Implemented:** Added `base_path` resolution in `config.py` (from `BASE_PATH` or `urlparse(site_url).path`) and routed all internal `href` attributes in `build.py` through `_url(path)`.

---

## Bug 8: GitHub Pages `base_url` Empty During Build Step
- **File:** `.github/workflows/daily-publish.yml` (`build_and_deploy` job)
- **Why:** `Build static site` referenced `${{ steps.pages.outputs.base_url }}` before the `Setup Pages` step had executed, causing `SITE_URL` to be empty unless `vars.SITE_URL` was manually set.
- **Root Cause:** `Setup Pages` (`id: pages`) was ordered *after* `Build static site` in the workflow file.
- **Solution Implemented:** Moved `Setup Pages` (`actions/configure-pages@v5`) immediately before `Build static site`.

---

## Bug 9: Concurrent Push Conflict in Daily Workflow
- **File:** `.github/workflows/daily-publish.yml` (`Commit new posts to repository` step)
- **Why:** If manual commits were pushed to `main` while the scheduled workflow was running, `git push` could be rejected as non-fast-forward.
- **Root Cause:** The workflow ran `git commit` and `git push` without rebasing onto any newer remote commits.
- **Solution Implemented:** Updated the step to run `git pull --rebase && git push` only when a new commit is created (`git diff --staged --quiet || (...)`).
