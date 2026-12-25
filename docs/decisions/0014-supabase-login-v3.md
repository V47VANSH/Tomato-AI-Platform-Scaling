# 0014. Supabase Auth for login only

- **Version:** 3
- **Status:** Accepted

## Context

The console needs accounts, password hashing, sessions, resets and protection against password guessing. The first design kept
an admin and a viewer password in environment variables. A proven service is safer than our own.

## Decision

- [Supabase Auth](https://supabase.com/docs/guides/auth) proves **who** a user is. It never decides **what** they may do.
- One hosted Supabase project is used for development and for the live site. It is in Sydney: Supabase offered only "Asia-Pacific" and chose the place itself. The local Supabase stack is not installed.
- The control plane checks each token itself with Supabase's public signing keys: signature, issuer, audience and expiry.
- Public sign-up is off. A platform admin creates accounts in the console.
- The environment holds only the **email** of the first admin. The first time that person signs in and no admin exists, they
  become Admin of the Platform team. No login password is stored by us anywhere.
- **Signing out ends the session here too.** Supabase puts the number of the session into each token. The console tells us when somebody signs out, and we keep that number until the token would have ended anyway. Such a token is refused at the next click.
- **A new password ends every other session** of that person, whether they chose it themselves or an admin gave it to them.
- Automated tests sign their own tokens with a test key, so they need no network.

## Alternatives considered

- **Our own login.** Runs offline and every line is ours, but password storage, resets and lockouts are easy to get subtly wrong and are not what makes this product useful.
- **Leave a copied session alone until its token ends.** That was version 2. A token lives for an hour, and we check it ourselves without asking anybody, so signing out did not reach a stolen copy.
- **Tokens that live for ten minutes.** No code, but a stolen one still works for ten minutes, and everybody would be out ten minutes after Supabase goes away.
- **Firebase Auth.** Equally able to log people in. Supabase is preferred because it can also host our Postgres later.
- **Supabase on this PC.** The first start [downloads about 1.9 GB](https://supabase.com/blog/local-supabase-project-per-agent-with-or-without-docker), which every developer would need beside our own images.

## Consequences

- Each click asks the database one more question: has this session ended? It is part of the question about the person's role, so it costs no extra round trip.
- Signing in needs the internet, even in development. LLM traffic does not: team API keys never involve Supabase.
- If Supabase is down, people already signed in continue until their token expires; nobody new can sign in.
- Sydney is far from India. One request took 0.4 s, asked from a PC in India with a new connection (median of 7). A person notices that when signing in, and nowhere else: the control plane checks tokens itself, and LLM requests never go there.
- [A region cannot be changed later](https://supabase.com/docs/guides/platform/regions). If our database ever moves to Supabase ([0016](0016-database-location-v1.md)), it needs a project of its own near the gateways.
- Supabase's own mail service sends only [2 emails an hour](https://supabase.com/docs/guides/auth/rate-limits), so new accounts get a temporary password from the admin and not an email invitation.
- [Free projects pause after a week without activity](https://supabase.com/pricing). After that nobody could sign in. A daily check signs in with a viewer account, and we confirm it keeps the project active.
- The Supabase secret key can manage all users. Only the control plane holds it.
