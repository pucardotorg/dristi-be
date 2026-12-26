# 0044 — Third-Party OAuth 2.0 Access

## Status

Proposed

Builds on `main`. Spec 0000 §6 keeps token authentication as a supported
direction next to `SessionAuthentication`; this spec settles which token
mechanism third-party applications use and wires it. First-party clients —
the web app's session cookie (0005, 0042) — are unchanged.

## References

- Specs: [`0000`](0000-api-coding-spec.md) §6, §9, §10,
  [`0005`](0005-registration-and-login.md) §4–5 (login, OTP, sessions),
  [`0027`](0027-structured-logging.md) (user-context binding),
  [`0037`](0037-integration-testing.md), [`0040`](0040-access-control.md)
- RFC 6749 (OAuth 2.0), RFC 7636 (PKCE), RFC 8252 (OAuth for native apps),
  RFC 9700 (OAuth 2.0 Security Best Current Practice)
- [django-oauth-toolkit](https://django-oauth-toolkit.readthedocs.io/) (DOT)

> **Scope note.** This spec owns how a third-party application obtains
> revocable, read-only API access on behalf of a user: the OAuth2 provider
> (#1–#3), authentication wiring (#4), the scope gate (#5), the consent
> screen (#6), client registration (#7), and the user's view of connected
> applications (#8). What a token holder may then do is the owning module's
> access control (0040), unchanged. Machine-to-machine access, write scopes
> and a developer portal are out of scope.

## Context

Today the only credential is the session cookie issued by `POST /sessions/`
(0005 §4.2). That serves the first-party web app and no one else:

- A third party calling `/api/v1/` has no way in at all, so the pressure
  will be to share credentials — hand the integrator a user's mobile number
  and OTP, or a password. That is the anti-pattern OAuth exists to remove:
  the platform loses auditability, the user loses control, and the third
  party holds a credential it should never have seen.
- Even for a well-behaved client, a cookie is the wrong shape: it couples
  the caller to CSRF rules and CORS origins meant for browsers, and it is
  one permanent, unscoped credential with no per-app revocation.
- 0000 §6 names `TokenAuthentication` as the baseline second mechanism, but
  it is deliberately not wired (the comment above
  `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]` in `settings/base.py`).
  This spec wires bearer tokens via OAuth2 instead, for the reasons in the
  design decisions.

| Driver | Where settled |
| --- | --- |
| Third-party mobile and browser apps acting for a user | Authorization Code + PKCE (#3) |
| User credentials never leave the platform | #2, #6 |
| Least privilege per integration | Read-only scope catalogue (#3, #5) |
| User can see and cut off a connected app | #8 |
| Vetting before anyone integrates | Admin-issued clients (#7) |
| Court-data auditability | Per-client attribution in logs (#9) |

## Goals

- A registered third-party application can run Authorization Code + PKCE
  against `/o/` and call `/api/v1/` with a bearer token, acting exactly as
  the consenting user.
- A token carries only read scopes from a fixed catalogue; every
  OAuth-reachable view declares the scopes it needs, and a view that does
  not fails closed, as spec 0000 §6 requires of gates.
- The four account gates of 0000 §6 (`IsAuthenticated`,
  `IsAuthenticatedAndRegistered`, `IsNotAwaitingApproval`,
  `HasAcceptedCurrentTerms`) apply to token requests exactly as to sessions.
- A user can list and revoke connected applications (#8).
- Staff register and manage client applications in Django admin (#7).
- The first-party session flow is unchanged in code and behaviour.

## Non-goals

- Machine-to-machine `client_credentials` (no user in the call), OIDC
  (`id_token`, userinfo), write scopes, per-client scope restriction beyond
  the global catalogue, a self-serve developer portal, webhooks, and the
  first-party mobile app's own token mechanism (0000 §6's
  `TokenAuthentication`, a separate decision when a first-party app exists).

## Proposed changes

### 1. Provider: django-oauth-toolkit

`django-oauth-toolkit` in `requirements/base.txt`, `oauth2_provider` in
`INSTALLED_APPS` (after `apps.api`, so the consent template override in #6
wins), `manage.py migrate` for DOT's tables (application, grant, access and
refresh tokens). The token tables churn on every request and join the other
exclusions in `CACHALOT_UNCACHABLE_TABLES`:
`oauth2_provider_application`, `oauth2_provider_accesstoken`,
`oauth2_provider_refreshtoken`, `oauth2_provider_grant`.

### 2. Endpoints

Mounted at `/o/` in `config/urls.py`, **without** DOT's application
management views (clients are admin-issued, #7):

```python
from oauth2_provider import urls as oauth2_urls

urlpatterns = [
    ...
    path(
        "o/",
        include((oauth2_urls.base_urlpatterns, "oauth2_provider"), namespace="oauth2_provider"),
    ),
]
```

That exposes `authorize`, `token`, `revoke` and `introspect`. The namespace
must stay `oauth2_provider`: DOT reverses its own URLs by that name.

### 3. Configuration

```python
# settings/base.py
OAUTH2_PROVIDER = {
    # Public clients (mobile, SPA) cannot hold a secret; PKCE is what makes
    # the code exchange safe for them. Required of every client type.
    "PKCE_REQUIRED": True,
    "ALLOWED_GRANT_TYPES": ["authorization-code"],
    # Delegated court data: a short-lived bearer with refresh rotation.
    "ACCESS_TOKEN_EXPIRE_SECONDS": 3600,
    "REFRESH_TOKEN_EXPIRE_SECONDS": 60 * 60 * 24 * 30,
    "ROTATE_REFRESH_TOKENS": True,
    # Native apps redirect to a custom scheme; deployments extend the list.
    "ALLOWED_REDIRECT_URI_SCHEMES": env.list(
        "OAUTH2_REDIRECT_URI_SCHEMES", default=["https"]
    ),
    "SCOPES": {
        "profile:read": "Read your account and registration profile.",
        "cases:read": "Read cases you can access, and their documents.",
        "hearings:read": "Read hearings in cases you can access.",
        "orders:read": "Read orders in cases you can access.",
    },
}
```

A refresh token is issued with the authorization-code grant; rotation means
each use returns a new one and invalidates the old, so a replayed old token
kills the chain. DOT's default `REFRESH_TOKEN_GRACE_PERIOD` tolerates client
retries.

### 4. Authentication wiring

```python
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "oauth2_provider.contrib.rest_framework.OAuth2Authentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        # ... the four existing gates, unchanged, then:
        "apps.api.permissions.HasOAuth2Scopes",
    ],
    ...
}
```

- `OAuth2Authentication` reads `Authorization: Bearer <token>` and sets
  `request.user` from the token, so the four gates (0000 §6) apply to
  delegated calls with no changes to them. An advocate whose approval is
  pending is held out of third-party apps exactly as out of the web app.
- Failed bearer authentication raises DRF exceptions, so the existing
  exception handler renders the standard envelope (`E00102`/`E00103`,
  0000 §9). No new codes for 401s.
- Bearer requests carry no session cookie, so `CsrfViewMiddleware` does not
  apply to them — what non-browser clients need.
- The comment above `DEFAULT_AUTHENTICATION_CLASSES` in `settings/base.py`
  ("not yet wired") is updated to point here, and spec 0000 §6's baseline
  list gains `OAuth2Authentication`.

### 5. Scope enforcement

New module `apps/api/permissions.py`:

```python
class HasOAuth2Scopes(BasePermission):
    """Refuses an OAuth2 token that lacks the scopes the view declares.

    Session-authenticated requests pass: scopes constrain delegated
    third-party access only. A view that does not declare non-empty
    `required_scopes` has not been audited for third-party access, so a
    token is refused — forgetting fails closed (spec 0000 §6).
    """

    message = errors.INSUFFICIENT_SCOPE.message
    code = errors.INSUFFICIENT_SCOPE.code

    def has_permission(self, request, view):
        token = request.auth
        if not isinstance(token, AccessToken):
            return True
        required = getattr(view, "required_scopes", None)
        if not required:
            return False
        return token.is_valid(required)
```

`token.is_valid(required)` checks expiry and scope coverage. Views that opt
out of the default stack entirely (`AllowAny` endpoints such as OTP request)
never run this gate. It runs **last** in `DEFAULT_PERMISSION_CLASSES`, after
the terms gate, so failure precedence stays: unauthenticated → incomplete
registration → awaiting approval → terms → scope.

New error code in the common domain (`apps/api/errors.py`):

```python
INSUFFICIENT_SCOPE = define(
    "E00112", "The token does not have the scope this endpoint requires.", status=403
)
```

Every viewset that third parties may reach is tagged with
`required_scopes = [...]` from the catalogue in #3 — `CurrentUserView` with
`["profile:read"]`, the case viewsets with `["cases:read"]`, hearings with
`["hearings:read"]`, orders with `["orders:read"]`, and so on. The attribute
name matches DOT's convention so nothing fights it later. Completing the
audit across the domain apps is the bulk of the implementation (#12, step
6); the fail-closed test in #11 proves the audit cannot silently regress.

### 6. Consent screen and login handoff

DOT's `authorize` view is login-required and renders a consent form. Two
pieces are ours:

- **Template.** `apps/api/templates/oauth2_provider/authorize.html`
  overrides DOT's default (app directories load before `oauth2_provider`'s,
  per #1): platform branding, the client application's name, and the
  requested scopes rendered from the `SCOPES` descriptions in #3, with
  approve and deny actions.
- **Login handoff.** `LOGIN_URL` is unset today; the authorize view needs
  it to send an unauthenticated user to log in. It points at the
  first-party SPA's login route (env-driven, `OAUTH2_LOGIN_URL`), which
  logs the user in by OTP or password (0005 §5) and must honour `?next=`
  to return to `/o/authorize/?...`. This is the one frontend change the
  spec requires (`Q-2`).

`skip_authorization` stays `False` for every client this phase (`Q-3`).

### 7. Client registration

Clients are issued in Django admin. DOT registers `Application` (and the
grant/token models) by default; standard admin permissions decide who may
create them. Onboarding checklist, kept in the developer doc (#10):

- exact redirect URIs — HTTPS for web apps, a registered custom scheme or
  claimed App Link / Universal Link for mobile (schemes per #3); no
  wildcards, no localhost outside development;
- `client_type`: **public** for mobile and SPA (no secret; PKCE is the
  protection), **confidential** for server-side web apps;
- `authorization_grant_type`: `authorization-code` only;
- `user`: the owner's contact account (a staff account suffices);
- `skip_authorization`: off.

Stock DOT cannot restrict scopes per client; the catalogue in #3 is global.
Per-client restriction (a custom `OAuth2Validator`) is out of scope.

### 8. User self-service revocation

In `apps/users`, following the existing `users/me/` pattern:

```
GET    /api/v1/users/me/authorizations/                     → 200
DELETE /api/v1/users/me/authorizations/{application_id}/    → like DELETE /sessions/
```

`GET` lists one entry per application holding a valid token for the user:
application id and name, the union of granted scopes, and the earliest grant
date (from `AccessToken.created`). `DELETE` deletes the `AccessToken` and
`RefreshToken` rows for `(request.user, application)` — DOT's revoke
endpoint is client-facing and needs the token itself, which the user never
has — taking effect immediately, which is why the tokens stay database
backed (design decisions). An unknown application id is:

```python
AUTHORIZATION_NOT_FOUND = define(
    "E01017", "No connected application with this id.", status=404
)
```

Both endpoints take the default gate stack: only a registered, approved,
terms-current account reaches them — the same rule as everything else a
signed-in user does.

### 9. CORS, throttling, logging

- **CORS** stays env-driven (`CORS_ALLOWED_ORIGINS`); a browser-based third
  party's origin is added per deployment. Native apps send no `Origin` and
  need nothing.
- **Throttling.** DOT's `authorize` and `token` views are plain Django
  views, so DRF throttles do not reach them; `/o/token/` is a credential
  endpoint and is rate-limited at the ingress (`Q-5`).
- **Logging** follows 0027's user-context hook, which already anticipates
  this wiring: after `OAuth2Authentication` runs, rebind `user_id` and bind
  the client application id, so every delegated request is attributable to
  user *and* client.

### 10. OpenAPI and developer documentation

`SPECTACULAR_SETTINGS` gains the scheme via `APPEND_COMPONENTS` — an
`oauth2` security scheme, `authorizationCode` flow, `authorizationUrl`
`/o/authorize/`, `tokenUrl` and `refreshUrl` `/o/token/`, and the scope
catalogue — so Swagger UI's *Authorize* runs the real flow end to end.

The onboarding doc lives with the other integration plans at
`docs/integration-plans/0044-third-party-oauth.md`: how to request a client
(#7's checklist), the Authorization Code + PKCE flow with an example, the
scope catalogue, token refresh and rotation behaviour, and revocation. The
error catalogue in Swagger documents `E00112` and `E01017` itself (0000
§10).

### 11. Testing

pytest, mirroring 0037's approach where a full flow is exercised:

- authorize without `code_challenge` → rejected (PKCE is mandatory);
- full round trip: authorize → code → token → bearer call passes all four
  account gates → `200`;
- a token lacking a tagged view's scope → `403` `E00112`; the same view
  with a session cookie → `200` as before;
- an OAuth-reachable test view **without** `required_scopes` → `403` for a
  token (fail-closed), `200` for a session;
- refresh rotation: the old refresh token is refused after use;
- `DELETE` on an authorization removes the tokens → the next bearer call is
  `401`; unknown id → `404` `E01017`;
- regression: the session login, OTP and registration suites pass untouched;
- the generated schema contains the `oauth2` security scheme.

### 12. Implementation steps

Each step's check precedes the next.

1. Add DOT to `requirements/base.txt`, `INSTALLED_APPS`, cachalot
   exclusions (#1) → `manage.py migrate && manage.py check` clean.
2. Mount `/o/` (#2) → the four endpoints answer 400/405, not 404.
3. `OAUTH2_PROVIDER` settings (#3) → a password-grant request to
   `/o/token/` is refused; a code request without PKCE is refused.
4. Wire `OAuth2Authentication` and update the stale settings comment (#4) →
   a garbage bearer token returns the standard `E00103` envelope.
5. `HasOAuth2Scopes` + `E00112`, placed last in the default stack (#5) →
   fail-closed test passes for a token on an untagged view; sessions
   unaffected.
6. Tag `required_scopes` across the domain apps (#5) → scope tests in #11
   pass for the catalogue.
7. Consent template + `LOGIN_URL` (#6) → browser walkthrough: login →
   consent → code → token.
8. Admin onboarding doc section (#7) → a public and a confidential client
   created in admin complete the flow.
9. Authorizations endpoints + `E01017` (#8) → list and revoke behave as
   specified.
10. CORS note, ingress throttle note, log rebinding, spectacular scheme,
    developer doc (#9, #10) → schema renders the scheme; logs carry
    `user_id` and client id on a delegated call.

## Design decisions

| Decision | Rejected alternative | Why |
| --- | --- | --- |
| django-oauth-toolkit as the authorization server | Hand-rolled provider; authlib; `djangorestframework-simplejwt` alone | An authorization server is exactly the code not to hand-roll. DOT is maintained, speaks DRF out of the box (authentication, scope classes, introspection), supports PKCE, and keeps an OIDC path open. SimpleJWT issues tokens but is not an authorization server — no consent, no client registry, no third-party story. |
| OAuth2 bearer tokens for third parties | Wiring DRF `TokenAuthentication` (0000 §6's named second mechanism); per-user API keys | Both are one permanent, unscoped secret per user: no expiry, no consent, no per-app revocation. OAuth2 tokens expire, carry scopes, are issued per client after consent, and die per app on revocation (#8). `TokenAuthentication` remains the first-party option, out of scope here. |
| Authorization Code + PKCE only | Implicit; resource-owner password grant | Implicit is deprecated by the Security BCP (RFC 9700). The password grant teaches users to type their mobile number and OTP into a third party — the anti-pattern this spec exists to remove. PKCE makes public clients safe without a secret (RFC 8252). |
| Fixed read-only scope catalogue | Full per-module read/write scopes from day one | Smallest surface that unblocks integrators. Every write scope is a court-data integrity question for the owning module (0040), not a gate to hand out at onboarding. |
| Fail-closed `required_scopes` audit (#5) | DOT's `TokenHasScope`; `TokenMatchesOASRequirements` | `TokenHasScope` refuses session callers (`request.auth` is `None`) and *passes* any token when a view forgets `required_scopes` — open in the wrong direction on both sides. Deriving scopes from the schema hides the audit in decorators. 0000 §6: forgetting fails closed. |
| Admin-issued clients (#7) | Self-serve developer portal | Integration volume does not justify a portal, and vetting is a feature at this stage. |
| Database-backed access tokens (DOT default) | JWT access tokens | Revocation (#8) must take effect the moment a user disconnects an app; JWTs are unrevocable until expiry. DOT can switch token format later without a client-visible change. |
| 1-hour access token, 30-day rotating refresh | Long-lived tokens; non-rotating refresh | Limits the window of a leaked bearer; rotation turns a replayed refresh token into a killed chain. |
| Revocation by deleting token rows (#8) | DOT's per-token revoke endpoint | That endpoint is client-facing and needs the token itself; the user's "disconnect this app" needs every token of the pair gone. |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| **Q-1** | Who approves a new third-party client, and on what criteria? Governance, not code. | #7 |
| **Q-2** | Which frontend route serves as the login handoff for authorize, and does it honour `?next=` today? | #6 |
| **Q-3** | May vetted (e.g. government) clients skip the consent screen (`skip_authorization`)? | #6, #7 |
| **Q-4** | Is user-level read enough, or must an integrator be restricted to a subset of the user's cases (e.g. only referred cases)? | #5 |
| **Q-5** | What rate limits apply to `/o/token/` and `/o/authorize/` at the ingress? | #9 |

## Out of scope

- OIDC (`id_token`, userinfo endpoint) and "Log in with DRISTI" as an
  identity product; `GET /users/me/` under `profile:read` covers identity.
- Machine-to-machine `client_credentials`; a caller with no user needs a
  parallel client identity that the account gates (0000 §6) do not model.
- Write scopes for third parties.
- Per-client scope restriction (custom DOT validator).
- A self-serve developer portal and a public developer site.
- Webhooks; polling under a read scope is the integrator's burden for now.
- The first-party mobile app's own token mechanism (0000 §6's
  `TokenAuthentication`); decided when a first-party app exists.
- JWT access tokens; token introspection for external resource servers.

## Affected files

- `src/requirements/base.txt` (django-oauth-toolkit)
- `src/config/settings/base.py` (`INSTALLED_APPS`,
  `CACHALOT_UNCACHABLE_TABLES`, `OAUTH2_PROVIDER`, `REST_FRAMEWORK`
  authentication and permission classes and the comment above them,
  `LOGIN_URL`, `SPECTACULAR_SETTINGS`), `production.py` (env notes)
- `src/config/urls.py` (`/o/` mount)
- New: `src/apps/api/permissions.py` (`HasOAuth2Scopes`),
  `src/apps/api/templates/oauth2_provider/authorize.html`
- `src/apps/api/errors.py` (`E00112`), `src/apps/users/errors.py` (`E01017`)
- `src/apps/users/views.py`, `serializers.py`, `urls.py` (authorizations
  endpoints)
- `src/apps/*/views.py` (`required_scopes` tags — the audit in #5)
- `spec/0000-api-coding-spec.md` §6 (baseline list)
- `docs/integration-plans/0044-third-party-oauth.md`
- Tests: `src/apps/api/` (permission, wiring, schema), `src/apps/users/`
  (authorizations), an OAuth flow test alongside 0037's

## Related specs

- [`0000`](0000-api-coding-spec.md) — §6's baseline gains
  `OAuth2Authentication`; §9 owns the error codes; §10 the schema rules.
- [`0005`](0005-registration-and-login.md) — login and OTP, which the
  authorize handoff reuses; its §1's token-auth note lands here.
- [`0027`](0027-structured-logging.md) — the user-context hook this spec
  finally exercises, extended with the client id.
- [`0040`](0040-access-control.md) — module access rules a delegated token
  still answers to.
- [`0042`](0042-employee-login.md) — employees log in through the same
  handoff if they use a third-party app.
