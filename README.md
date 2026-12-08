# BoardBlog Global Backlink Engine V5 FINAL

- GitHub Actions discovers public blog candidates using Bing RSS.
- Checks robots.txt and page HTML for comment-system signals.
- Generates short topic-adapted comment drafts and includes https://www.boardblog.net.
- Supports editing, individual approval, bulk approval, copying and JSON backup.
- Draft queue is stored in browser localStorage.

Important: approval marks a draft as approved in your local queue; it does not publish to third-party blogs. No anonymous mass-comment submission, CAPTCHA bypass or spam-filter evasion. Publish manually only where site rules allow. Comment form signals do not prove anonymous posting or dofollow links. Review drafts before use. Bing result availability is not guaranteed.

Install: upload all files (including .github) to the root of the main branch; enable Actions read/write permissions; Settings → Pages → GitHub Actions; run the workflow from Actions. Daily schedule: 07:23 UTC (normally 10:23 Türkiye time; GitHub may delay scheduled runs).

Tests: python scripts/validate.py ; python -m py_compile scripts/discover.py scripts/validate.py ; node --check assets/app.js
