# Vendored libraries

## supabase-js

- File: `supabase-js.js` in the repo root.
- Version: **2.120.1**, pinned.
- Build: the official UMD bundle `dist/umd/supabase.js` from the npm package `@supabase/supabase-js`.
- Fetched from: `https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.120.1/dist/umd/supabase.js`
- Loaded by: `index.html` and `match.html`, both with `<script src="./supabase-js.js"></script>`.

Why it is self-hosted and pinned (19 December 2026): both pages used the jsdelivr CDN with a floating major tag (`@supabase/supabase-js@2`). That caused two problems. A blocked or slow CDN left the page on a dead spinner until the 9-second timeout card, because the whole app waited on that one request. And because the tag floated the major version, every new supabase release changed the app silently, with no review and no way to roll back.

Hosting the file ourselves takes the third-party CDN off the critical path: the only network the page needs is our own site and Supabase itself. Pinning the version makes upgrades a deliberate act.

To upgrade: download `dist/umd/supabase.js` for the target version, replace `supabase-js.js`, update the version above, then verify on the live site that `match.html` renders a fixture and saves a prediction before committing.
