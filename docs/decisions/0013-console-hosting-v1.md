# 0013. Console on Vercel, reached through its own server side

- **Version:** 1
- **Status:** Accepted

## Context

Evaluators need a frontend link. The console can change budgets and keys, so its access to the control plane must be protected.

## Decision

The console runs on Vercel. The browser talks to the console's server side, and only that side calls the control plane, passing on the signed-in user's token. Login is [0014](0014-supabase-login-v1.md); what a user may do is [0015](0015-roles-and-permissions-v1.md).

## Alternatives considered

- **Cloudflare Pages.** Also fine; Next.js runs on Vercel with the least setup.
- **Browser calls the control plane directly.** One hop fewer, but the token would be readable by scripts on the page.

## Consequences

- The backend host is still open.
