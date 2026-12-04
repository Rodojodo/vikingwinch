# Viking Winch Authentication and Authorization

This document describes how authentication works across the Viking Winch frontend, FastAPI backend, and database. Clerk is the sole identity provider. Microsoft accounts sign in through Clerk's Microsoft connection; the application has no separate Microsoft integration.

## 1. Security boundaries

The application has three distinct security boundaries:

1. **The identity provider** authenticates the user and issues a signed access token.
2. **The FastAPI backend** validates that token and converts it into an application principal.
3. **The database authorization layer** checks that principal against the requested squadron, winch, and operator records.

The frontend controls the user experience, but it is not trusted to make authorization decisions. The backend repeats the important checks for every protected operation before reading or mutating operational data.

## 2. Clerk flow

### 2.1 Sign-in

`src/main.tsx` creates a `ClerkProvider` using the configured publishable key. If the key is missing, it renders a configuration error instead of the app. `src/pages/App.tsx` then uses Clerk hooks to determine whether the user is loaded, signed in, or signed out.

When the user is signed out, the app renders `LoginPage`. When signed in, the
app requests `/operators/me` and opens the operational winch application only
when the authenticated account resolves to one local operator.

### 2.2 API token creation

Clerk authentication and API authentication are separate concepts:

- The Clerk session establishes that the browser user is signed in.
- A Clerk JWT template creates a token intended for the Viking Winch API.

The template name is configurable through `VITE_CLERK_JWT_TEMPLATE` and defaults to `vikingwinch_api`:

```text
VITE_CLERK_JWT_TEMPLATE=vikingwinch_api
```

When `App` mounts, it registers a token provider with `setApiTokenProvider`. That provider calls:

```ts
getToken({template: CLERK_JWT_TEMPLATE})
```

The template must produce a token whose issuer, audience, and signing keys match the backend's Clerk configuration:

```text
CLERK_ISSUER=https://your-clerk-issuer
CLERK_AUDIENCE=vikingwinch_api
CLERK_JWKS_URL=https://your-clerk-issuer/.well-known/jwks.json
```

The token only needs to identify the Clerk user. On first sign-in, the backend
uses the verified Clerk `sub` to retrieve the user through the Clerk Backend
API using `CLERK_SECRET_KEY`. The backend reads administrator-managed Clerk
`public_metadata` fields named `operator_sn` and `squadron_id`, validates them
against the local database, and creates or updates the local operator
projection. The local database remains the authorization source after
provisioning.

### 2.3 Attaching the token to requests

All frontend API calls go through `src/core/http/fetchClient.ts`. Before making a request, `apiFetch` asks the registered provider for a token. When a token is available and the caller has not already supplied an `Authorization` header, the client sends:

```http
Authorization: Bearer <access-token>
```

The token provider is cleared when the relevant auth component unmounts. This prevents a stale provider from being used after leaving the authenticated app.

## 3. Microsoft accounts and invitations

### 3.1 Signing in with Microsoft

Microsoft sign-in is a Clerk connection, not a separate integration. Enable it in the Clerk dashboard under **SSO connections** → **Microsoft**. To limit sign-in to the organisation, give the connection custom Microsoft app credentials and restrict sign-in to the organisation's email domain.

No code change is needed: the `<SignInButton mode="modal">` on `LoginPage` shows the Microsoft option once the connection is enabled.

### 3.2 Invite-only sign-up

Clerk's sign-up mode is **Restricted**, so accounts can only be created from an invitation. `LoginPage` therefore offers sign-in only; an invited user completes registration from the invitation link.

Each invitation must carry this `public_metadata`, which Clerk copies onto the new user:

| Field | Required | Meaning |
|---|---|---|
| `operator_sn` | Yes | The operator's service number; becomes `operators.service_no`. The legacy key `service_no` is accepted as a fallback. |
| `squadron_id` | Yes | Must match an existing `squadrons.id`. |

The Clerk user must also have a non-empty first and last name; together they become `operators.name`.

### 3.3 What happens at sign-in

- On the first authenticated API request, the backend fetches the Clerk user, validates the metadata, and creates the local operator row with the Clerk user ID in `auth_subject`.
- On later sign-ins, it refreshes the operator's name and squadron from Clerk.
- If the metadata names a squadron that does not exist, the request is rejected with `403`.
- If the metadata's `operator_sn` is already linked to a different Clerk user, or changes for an already-linked user, the request is rejected with `403`. Relinking is an administrator action in the database.

## 4. Backend token validation

The backend implementation is in `backend/auth.py`. Protected routers depend on `get_current_principal`, which performs the following sequence:

1. Require an HTTP Bearer token.
2. Load the Clerk issuer, audience, and JWKS URL (`503` if any is missing).
3. Reject the token with `401` if its issuer is not Clerk's, before any key lookup.
4. Download or reuse Clerk's JWKS client and find the token's signing key (`401` if the key is unknown).
5. Verify the JWT signature using an allowed asymmetric algorithm.
6. Verify the configured issuer and audience.
7. Require `exp`, `iat`, and a non-empty `sub` claim.
8. Resolve `sub` to a local operator and convert the result into a `Principal`.

Step 3 reads the token's issuer before verification, but only to reject a token from another issuer early; without it, that token's unknown signing key would force a key refetch. Nothing read from an unverified token is ever used to accept it.

### 4.1 Failure responses

Authentication failures use standard HTTP semantics:

- `401 Unauthorized`: missing, malformed, expired, wrong-issuer, unknown-signing-key, invalid-signature, or invalid-audience token.
- `403 Forbidden`: a valid token exists, but it is not mapped to the required squadron or operator.
- `503 Service Unavailable`: the server is missing Clerk configuration or cannot reach Clerk's JWKS endpoint.

The backend logs rejection reasons without logging token contents.

## 5. The application principal

After validation, the backend represents the caller with the immutable `Principal` dataclass:

```python
Principal(
    subject="user_2abc...",  # Clerk user ID
    squadron_id="123 VGS",
    operator_sn="SGT-2005",
)
```

Every principal is one individual operator: `operator_sn` and `squadron_id` come from the local operator row resolved from the Clerk `sub`. Authorization checks compare the requested squadron, winch, and operator against these values.

`Principal` also has a `bypass_authorization` flag, `False` by default. Only the test dependency override in `backend/conftest.py` sets it; a principal built from a real token never does.

## 6. Route protection

The domain routers attach `Depends(get_current_principal)` at router level. This means all endpoints in the following groups require a bearer token:

- day-log routes
- launch routes
- operator routes
- squadron routes
- winch routes

Endpoints also receive the principal explicitly when they need resource-level authorization. This keeps authentication and authorization separate:

- Router dependency: “Is there a valid authenticated principal?”
- Authorization helper: “Can this principal access this exact resource?”

The `/health` endpoint is intentionally separate and remains usable for service/database health checks. It checks database connectivity, not user authentication.

## Development reset authorization

The `POST /dev/reset-testvgs` endpoint is protected by both authentication and
an explicit administrator allow-list. Configure the backend with:

```text
ENVIRONMENT=preview
ADMIN_OPERATOR_SERVICE_NOS=OFF-1001

APP_TIMEZONE=UTC
```

The endpoint is available only when `ENVIRONMENT` is `local` or `preview`;
`production` is always denied server-side. The frontend reset control
is separately rendered only when `VITE_ENVIRONMENT` is one of those
development values. Configure production explicitly as
`ENVIRONMENT=production` and do not configure administrator service numbers
there.

## 7. Resource-level authorization rules

### Winches

`authorize_winch` loads the winch and checks its squadron:

- Individual-operator principals may access only winches in the resolved
  operator's squadron.

This check is applied to winch reads, day-log operations, launch creation, launch correction, launch listing, remarks, repairs, and launch deletion.

### Operators

`authorize_operator` ensures the requested operator exists and matches the caller's authorization:

- An individual-operator principal may access only the operator represented by its token when an operator is supplied as an action actor.
- Individual users may read other operators in their own squadron where the
  operational workflow needs trainee, worker, or supervisor records.

Launches and day logs also validate that the submitted operator and squadron match the authorized winch. This prevents a caller from supplying an otherwise valid operator or squadron belonging to another resource.

### Squadrons

`authorize_squadron` limits individual-operator principals to their resolved
local squadron.

## 8. Configuration responsibilities

### Backend

The backend requires all four Clerk settings. If one is missing, protected requests fail with `503` rather than silently skipping validation:

```text
CLERK_ISSUER=...
CLERK_AUDIENCE=...
CLERK_JWKS_URL=...
CLERK_SECRET_KEY=...
```

`CORS_ALLOWED_ORIGINS` is a comma-separated allowlist. If set, it replaces the local default list. Production deployments should set it explicitly to the deployed frontend origin.

### Frontend

The frontend needs:

```text
VITE_CLERK_JWT_TEMPLATE=vikingwinch_api
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=...
VITE_API_URL=...
```

Each Clerk user must have an individual account. Each invitation must set
`public_metadata.operator_sn` and `public_metadata.squadron_id` (see §3.2);
the first authenticated API request then creates the local operator row with
the Clerk user ID in `auth_subject`. Existing
operators are refreshed from the Clerk profile on sign-in. Shared squadron
credentials are not supported after cutover, and the frontend no longer asks
the user to select an operator.

## 9. CORS versus authentication

CORS is a browser-origin policy, not an authentication mechanism. It controls which browser origins may read responses from the API. A non-browser client can still send requests without CORS being involved, so every protected API route must continue to validate its bearer token.

The backend's built-in defaults now allow only the local Vite origin:

```text
http://localhost:5173
http://127.0.0.1:5173
```

The deployed frontend origin should be supplied through `CORS_ALLOWED_ORIGINS`; it is not hard-coded into the application defaults.

## 10. End-to-end request sequence

A protected request follows this sequence:

```text
Invited user signs in to Clerk (email or Microsoft)
        |
        v
Clerk session is available in the React app
        |
        v
getToken({ template: "vikingwinch_api" })
        |
        v
apiFetch adds Authorization: Bearer <JWT>
        |
        v
FastAPI HTTPBearer extracts the token
        |
        v
backend loads the Clerk issuer, audience and JWKS configuration
        |
        v
JWT signature, issuer, audience, exp, iat, and sub are verified
        |
        v
the backend resolves the Clerk subject to a database operator
        |
        v
route authorization checks squadron/winch/operator ownership
        |
        v
repository reads or writes the database
```

At no point does the backend trust browser-selected operator, squadron, or
client-side profile data as proof of authorization. Provider identity is resolved
server-side to the local operator and squadron records.

## 11. Operational checklist

Before deploying the authenticated stack:

1. Configure the backend Clerk issuer, audience, JWKS URL, and secret key.
2. Configure the frontend API URL and the Clerk publishable key.
3. Ensure the Clerk JWT template's audience matches `CLERK_AUDIENCE`.
4. Invite each operator with `public_metadata.operator_sn` and
   `public_metadata.squadron_id` set on the invitation.
5. Enable the Microsoft connection in Clerk and set sign-up to Restricted
   (invite-only).
6. Set `CORS_ALLOWED_ORIGINS` to the exact deployed frontend origin.
7. Confirm the frontend sends an `Authorization` header to a protected endpoint.
8. Confirm requests without a token receive `401`.
9. Confirm a valid user from another squadron receives `403` for the protected resource.
10. Keep `/health` available for platform health checks, but do not use it as proof that protected business routes are accessible.
