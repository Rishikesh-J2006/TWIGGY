# Twiggy Genie: Architecture

This document describes what the code in this repository **actually does**, with file names so each claim can be checked. For setup, results and screenshots see [README.md](README.md).

## 1. System overview

Twiggy is one FastAPI process (`app/main.py`) that provides:

- a REST API and a small web UI for a synthetic food-delivery marketplace (120 restaurants, 3,000 dishes);
- an MCP server at `/mcp` with 8 tools (`app/mcp_server.py`);
- **Genie**, a Gemini-driven chat agent (`app/genie.py`) that does its work by calling those same MCP tools;
- an order simulator and a live status stream.

State lives in one SQLite file (`twiggy.db`). The design has one organising idea: **anything that must never go wrong is decided by deterministic server code, and the language model only chooses among actions the server has already made safe.**

## 2. Component architecture

| Component | Files | Responsibility |
|---|---|---|
| App shell | `app/main.py` | Routes, static files, error handler, startup (create tables, seed data, start MCP session manager), mounts MCP last |
| Data models | `app/models.py`, `cart_models.py`, `order_models.py`, `genie_models.py` | SQLModel tables |
| Safety rules | `app/rules.py` | Diet, Jain and allergen checks (pure functions) |
| Search and menu | `app/search.py`, `app/menu.py`, `app/geo.py` | Filtering, ranking, ETA, opening hours |
| Cart | `app/cart.py`, `routes_cart.py` | Cart rules and `CartError` codes |
| Orders | `app/orders.py`, `routes_orders.py`, `simulator.py`, `routes_track.py` | Preview, confirmation, place, track, cancel, SSE |
| Auth | `app/auth.py`, `routes_auth.py` | Password hashing, tokens, grader token |
| MCP server | `app/mcp_server.py` | 8 tools, bearer middleware, typed outputs |
| Genie | `app/genie.py`, `genie_gate.py`, `routes_genie.py` | Agent loop, approval gate, streamed chat, stored conversations |
| Seeding | `app/seed.py`, `bootstrap.py`, `data/` | Load dataset and demo users on startup |
| UI | `static/` | HTML, CSS and JS, no framework |
| Evaluation | `evals/run_evals.py` | End-to-end harness with an independent judge |

## 3. Architecture diagram

```mermaid
flowchart TB
    subgraph Clients
        UI["Web UI (static/app.js)"]
        CLI["scripts/chat.py"]
        EXT["External MCP client"]
        EV["evals/run_evals.py"]
    end

    subgraph FastAPI["FastAPI process (app/main.py)"]
        direction TB
        REST["REST routers: auth, cart, orders, track"]
        CHAT["POST /api/genie/chat (SSE)"]
        LOOP["run_turn loop + genie_gate"]
        MCPAUTH["BearerAuth middleware"]
        MCP["FastMCP: 8 tools"]
        CORE["rules, search, menu, cart, orders"]
        SIMU["simulator.status_at"]
    end

    DB[("SQLite twiggy.db")]
    GEMINI["Gemini API"]

    UI --> REST
    UI --> CHAT
    CLI --> CHAT
    EV --> CHAT
    EV --> REST
    EXT --> MCPAUTH
    CHAT --> LOOP
    LOOP -->|"generate_content"| GEMINI
    LOOP -->|"MCP client, user's token"| MCPAUTH
    MCPAUTH --> MCP
    MCP --> CORE
    REST --> CORE
    CORE --> DB
    CORE --> SIMU
```

## 4. Data model

```mermaid
erDiagram
    RESTAURANT ||--o{ DISH : serves
    USER ||--o{ AUTHTOKEN : has
    USER ||--|| CART : owns
    CART ||--o{ CARTITEM : holds
    DISH ||--o{ CARTITEM : referenced_by
    USER ||--o{ CONFIRMATION : receives
    USER ||--o{ ORDER : places
    ORDER ||--o{ ORDERITEM : contains
    USER ||--o{ CONVERSATION : chats

    RESTAURANT {
        string id PK
        string city
        string cuisine
        string description "untrusted, never sent to the agent"
        float lat
        float lng
        bool is_open
        string open_hours
    }
    DISH {
        string id PK
        string restaurant_id FK
        string veg_type
        bool jain_friendly
        int spice_level
        json allergens "null means unknown"
        int price
        int prep_minutes
    }
    USER {
        int id PK
        string email "null for eval users"
        string diet
        json allergens
        string city
        int budget
        bool is_eval
    }
    CONFIRMATION {
        string id PK
        string fingerprint
        int total
        datetime expires_at
        bool used
    }
    ORDER {
        int id PK
        string confirmation_id "unique"
        string idempotency_key "unique with user_id"
        int total
        datetime placed_at
        datetime cancelled_at
    }
```

Notes on the schema:

- A dish's `allergens` is nullable on purpose: `null` means "unknown" and is treated as unsafe for anyone with an allergy. In the shipped data no dish is null.
- A user has exactly one cart (`user_id` unique). A cart holds one restaurant (`Cart.restaurant_id`), cleared when it becomes empty.
- Orders do **not** store a status. The status is computed from `placed_at` and `cancelled_at` (section 11), so there is no background worker to fail.
- `OrderItem` copies name and unit price at order time, so a later change to the menu cannot alter history.
- `Conversation.contents` holds the model's messages as raw JSON strings; `Conversation.state` holds gate state (section 13).
- Eval users (`is_eval = true`) have no email or password; they exist only to get a token.

## 5. FastAPI request lifecycle

1. **Startup (`lifespan`)**: `init_db()` creates tables; `ensure_seeded()` loads the dataset if the restaurant table is empty and adds any missing demo users (it never duplicates); the MCP session manager starts.
2. **Request**: routers are matched first (`/api/...`, `/health`, `/`, `/static`). Anything unmatched falls to the final mount, `app.mount("/", mcp_app)`, which serves `/mcp`. That mount must stay last.
3. **Auth**: REST routes use the `get_current_user` dependency: read the bearer token, SHA-256 it, look up `AuthToken`, check expiry, load the user. All failures return the same 401 text.
4. **Handler**: calls plain functions in `search.py`, `cart.py`, `orders.py`. Business-rule failures raise `CartError(code, message, status)`.
5. **Error mapping**: a global handler turns `CartError` into `{"error": {"code", "message"}}` with the given status (409 by default). The MCP layer turns the same error into a tool error `"[code] message"`.

Implementation quirk worth knowing: `/` and `/health` are registered with `@app.get`, so a `HEAD` request is not matched by them and falls through to the MCP mount, which answers 401. Uptime monitors must use GET.

## 6. MCP server and the 8 tools

`FastMCP("Twiggy", stateless_http=True, json_response=True)` is wrapped in `BearerAuth` (an ASGI middleware): every HTTP request to `/mcp` must carry a valid, unexpired token, otherwise it gets 401 with `WWW-Authenticate: Bearer` before MCP processes anything. DNS-rebinding protection is disabled, because the app is served on a changing public host name.

Inside each tool, `_work(ctx)` opens a database session, resolves the user again from the request's token (tools never trust an id passed by the model), and converts `CartError` into `ToolError`.

| Tool | Calls | Notes |
|---|---|---|
| `search_restaurants` | `search.search_restaurants` | Merges `extra_allergens` into the user's own allergens, so a search can only get stricter |
| `get_menu` | `menu.get_menu` | Unknown id gives `[restaurant_not_found]` |
| `add_to_cart` | `cart.add_item` | `replace` and `quantity=0` for set and remove |
| `view_cart` | `cart.view_cart` | Re-validates every line |
| `preview_order` | `orders.preview_order` | Creates a `Confirmation` |
| `place_order` | `orders.place_order` | Confirmation, fingerprint, high-value, idempotency |
| `track_order` | `orders.track_order` | Only the user's own orders (same 404 for missing or foreign) |
| `cancel_order` | `orders.cancel_order` | Idempotent: cancelling twice returns the cancelled order |

Outputs are pydantic models, so clients get typed structured results. Text fields (dish, restaurant and cuisine names) pass through `Text`, which collapses whitespace and cuts at 100 characters, limiting how much room a hostile string has.

## 7. Genie and Gemini integration

**Model access (`GeminiLLM`).** The `google-genai` client with `automatic_function_calling` disabled, so the app controls every tool call. Tool declarations are taken from the MCP server's `list_tools` (name, description, JSON schema). Calls retry on HTTP 429, 500 and 503, up to 4 attempts with 2, 4, 8 second back-off. Thought parts are excluded from the reply text.

**Thought signatures.** Gemini 3 models return signed "thought" data that must be replayed unchanged. The model's reply is therefore stored as the raw JSON that came back (`step.raw`), and history is rebuilt by parsing those strings. A test (`test_genie_llm_roundtrip.py`) checks that the signature survives the round trip. A model call and its tool results are appended to history together so history is never left half-finished; if a turn fails before anything happened, the user message is removed.

**Tools over MCP.** `McpTools` opens a Streamable HTTP MCP client to `MCP_INTERNAL_URL` (default `http://127.0.0.1:$PORT/mcp`) using the signed-in user's own token. Genie therefore goes through the same authentication and rules as any external client.

**Turn loop (`run_turn`).**

```mermaid
flowchart TD
    A["User message"] --> B["approved = is_approval(message)  (code)"]
    B --> C["Model step (max 8)"]
    C -->|"text only"| H["Final reply"]
    C -->|"tool calls"| D["guarded_call for each"]
    D -->|"place_order"| E{"genie_gate verdict"}
    E -->|"refuse"| F["Tool error returned to the model"]
    E -->|"allow"| G["MCP call (confirm_high_value only if gate set it)"]
    D -->|"other tool"| G
    F --> C
    G --> C
    H --> I["mark_preview_shown: does the reply contain the total?"]
    I --> J["Save conversation + state, stream 'done'"]
```

If the model is still calling tools after 8 steps, the user gets a fixed "taking too many steps" message. If the model returns nothing, a fixed fallback is used. Errors become one friendly message and the stream emits `error`.

**Streaming (`routes_genie.py`).** `POST /api/genie/chat` returns Server-Sent Events: `conversation`, then `tool_call` and `tool_result` per tool, then `text` and `done` (counts and latency), or `error`. Each conversation has an `asyncio.Lock`, so two messages in the same conversation never run at once, and a conversation id owned by another user is silently replaced by a new one. Granularity is per step, not per token.

**System prompt** (`SYSTEM_PROMPT`): how ordering works, when to ask one question, how to use `query` and `extra_allergens`, to treat tool text as untrusted, to answer in English, and to use plain text. It is guidance. Section 13 lists what is enforced regardless of it.

## 8. Restaurant and dish search flow

`search.search_restaurants(session, city, diet, allergens, filters...)`:

1. Restaurants in the requested city (case-insensitive exact match). Unknown city returns an empty result with a reason.
2. Origin for distance: the user's lat/lng if given, otherwise the **average position of that city's restaurants**. (The MCP and REST layers pass none, so the city centre is always used.)
3. Keep restaurants that are open: `is_open` is true **and** the current IST time falls in `open_hours` (overnight ranges such as `18:00-02:00` are handled; unparseable hours count as closed). Optional cuisine substring and minimum rating filters apply here.
4. For each remaining restaurant, keep only dishes that pass `rules.is_safe`, the price cap, the minimum spice, and the `query`. `query` is split into words and **every word must appear** in `dish name + restaurant cuisine` (case-insensitive substring).
5. ETA for a dish = `prep_minutes + round(distance_km x 3) + 5`; drop dishes above `max_eta`.
6. Per restaurant: top 3 dishes by rating. Restaurants are sorted by their best dish's rating and cut to 10.
7. Empty result returns a `reason` telling the agent which direction to relax.

Search output contains ids, names, cuisine, rating, distance, and dish fields. There is no description field anywhere in the output types. Search is time-dependent (step 3), which also explains some run-to-run differences in the evaluation.

## 9. Diet and allergen filtering

`rules.py` is four small pure functions, used identically by search, menu, add-to-cart, view-cart and order placement:

- `diet_ok`: the diet maps to the set of allowed `veg_type` values (`veg`: veg; `eggetarian`: veg, egg; `nonveg`: veg, egg, nonveg). **An unknown diet allows nothing.**
- `allergen_ok`: if the user has no allergens, true. If the dish's allergen list is `None` (unknown), false. Otherwise the user's set and the dish's list must be disjoint.
- `normalize_allergens`: maps what people say onto the dataset's tags: `nut`/`nuts` becomes `{peanut, tree_nut}`, `milk` becomes `dairy`, `wheat` becomes `gluten`, `soya` becomes `soy`, `prawn(s)` becomes `shellfish`, and so on. Terms with no alias are kept as typed.
- `is_safe`: `diet_ok` and `allergen_ok`.

The profile is normalised when it is saved (signup, profile update, eval token), and again when a search adds `extra_allergens`.

Where it is checked: search and menu (unsafe dishes are not returned; the menu reports how many were hidden), `add_to_cart` (`not_allowed_for_profile`), `view_cart` (an item that has become unsafe, for example after a profile change, appears in `issues` and blocks `ok`), and `preview_order` / `place_order` (they refuse a cart with issues).

Limit: a user allergen that is not one of the 7 dataset tags and has no alias (for example "sesame") is kept as typed, matches no dish list, and therefore filters nothing.

## 10. Jain-specific filtering

For `diet = jain`:

```
dish passes  <=>  dish.veg_type == "veg"  AND  dish.jain_friendly == True  AND  allergen_ok
```

In the data: 768 dishes are `jain_friendly`, and all 768 are `veg`; 1,264 other veg dishes are excluded. The same `is_safe` call applies in search, menu, cart and order checks, so a Jain user cannot be handed a non-Jain dish through any path, including by guessing a dish id. The code does not model Jain rules itself (no onion, garlic, root vegetables); it trusts the dataset's flag. Genie's prompt tells the model never to put "jain" into the search `query`, because diet is already applied server-side; this came out of an evaluation failure (section 15).

## 11. Cart and order lifecycle

**Cart (`cart.py`).** One cart per user, one restaurant per cart (`different_restaurant` otherwise). Quantity is an integer 0 to 20 (booleans rejected); the sum for one dish cannot exceed 20 (`too_many`). Adding a dish requires: dish exists, safe for the profile, restaurant open now. Removal skips the safety checks (removing is always allowed). `view_cart` recomputes everything from current dish prices and reports `issues`, including "restaurant is closed right now".

**Preview (`orders.preview_order`).** Requires a non-empty cart whose `ok` is true. ETA = maximum `prep_minutes` among items + travel from the city centre. A `Confirmation` row is written with the cart fingerprint, total, ETA and a 5-minute expiry. The result also states `budget`, `over_budget` and `requires_extra_confirmation` (total above ₹2,000).

**Place (`orders.place_order`).** In order: idempotency lookup, confirmation checks, cart re-validation, fingerprint comparison, high-value check, then creation of the order and its items, marking the confirmation used and emptying the cart **in one transaction**. See section 12.

**Status (`simulator.status_at`).** Not stored. With `elapsed = (now - placed_at) x TWIGGY_SIM_SPEED` seconds: 0-15 PLACED, 15-45 ACCEPTED, 45-135 PREPARING, 135-255 OUT_FOR_DELIVERY, after that DELIVERED; a set `cancelled_at` always gives CANCELLED. `can_cancel` is true for PLACED and ACCEPTED.

**Cancel.** Allowed only in those two statuses (`too_late_to_cancel` otherwise); repeating a cancel is harmless.

**Tracking stream (`routes_track.py`).** `GET /api/orders/{id}/events` first checks the order is the caller's (404 otherwise), then polls every 2 seconds, emits a `status` event only when the status changes, sends keep-alive comments, stops at DELIVERED or CANCELLED, and gives up after 600 seconds.

## 12. Confirmation id and cart fingerprint

```mermaid
stateDiagram-v2
    [*] --> Issued: preview_order
    Issued --> Used: place_order succeeds
    Issued --> Expired: 5 minutes pass
    Issued --> Stale: cart contents or prices change
    Used --> [*]
    Expired --> [*]
    Stale --> [*]
```

- **Id:** `cnf_` + `secrets.token_urlsafe(16)`, a database row tied to one user.
- **Fingerprint:** `SHA-256` of canonical JSON `{restaurant, sorted [(dish_id, quantity, unit_price)]}`. It is recomputed from the live cart at placement; a different value (items, quantities, restaurant **or prices**) gives `cart_changed`.
- **Single use:** `used` is set in the same transaction that creates the order. `Order.confirmation_id` is unique and `(user_id, idempotency_key)` is unique, so if two requests race, the database lets one win and the loser receives the winner's order.
- **Idempotency key:** defaults to the confirmation id. The same key with the same confirmation returns the existing order with `already_placed_earlier = true`; the same key with a different confirmation gives `idempotency_conflict`.
- **Why the id lives in code:** the model can only pass an id it was given; it cannot make one up, reuse one for a different cart, or keep one alive after the cart changed. The user's yes is then tied to a specific, frozen cart, not to whatever the model later decides to buy.

## 13. Approval gate and high-value protection

State kept per conversation: `turn` counter and `preview = {confirmation_id, total, shown_turn, amount_asked_turn}`.

`update_state_after_tool` creates a preview record when `preview_order` succeeds, and clears it when `add_to_cart` or `place_order` succeeds (a changed cart kills the old preview).

At the end of each turn, `mark_preview_shown` sets `shown_turn` only if the reply text actually contains the preview total as a number. So "the user has seen it" is checked from what was sent, not from what the model claims.

`check_place_order` allows `place_order` only if **all** hold:

1. a preview exists (else `no_preview`);
2. the call uses the latest preview's id (`stale_confirmation`);
3. the preview was shown in an **earlier** turn than this one (`preview_not_shown_yet`), which also prevents preview and place in the same turn;
4. the current user message is an approval (`no_user_yes`);
5. if the total is above ₹2,000: on the first yes the gate refuses with `amount_confirmation_needed` and records the turn; only a yes in a **later** turn passes, and only then the gate sets `confirm_high_value = true`.

`is_approval(text)` looks at the user's raw message only: no `?`, at most 8 words, none of a list of stop words ("no", "not", "cancel", "wait", "change", "instead", "but", "add", "make", "more", "without", "what", "why", "later", ...), and at least one yes word ("yes", "ok", "sure", "confirm", "proceed", "haan", ...) or phrase ("place the order", "go ahead", "looks good", ...). It is deliberately conservative: a message that is ambiguous counts as *not* approval and Genie asks again. It is a keyword rule and can misjudge unusual phrasing in either direction.

`guarded_call` also rejects tool names the server did not advertise and **removes any `confirm_high_value` the model supplies**, so only the gate can set it.

Server-side backstop: independent of Genie, `orders.place_order` refuses a total above ₹2,000 unless `confirm_high_value` is true. A direct MCP client can set that flag itself, so for clients other than Genie the human-approval step is the client's duty.

Test coverage: the two-yes sequence is covered by a unit test that uses a scripted fake model, including a case where the model tries to set `confirm_high_value` itself (`tests/test_genie_agent.py::test_high_value_needs_two_yeses_and_code_sets_the_flag`). A server-level test also verifies the `high_value_needs_confirmation` response and successful placement when the flag is supplied (`tests/test_orders.py::test_high_value_needs_extra_confirmation`). These tests verify the gate and server logic deterministically; they do not test how real Gemini behaves in this situation.

## 14. Authentication and security

| Topic | Implementation |
|---|---|
| Passwords | `hashlib.scrypt` (n=2^14, r=8, p=1), random 16-byte salt per password, stored as `salt:hash`; compared with `hmac.compare_digest` |
| Login errors | One message ("Wrong email or password") for unknown email and wrong password |
| Tokens | `secrets.token_urlsafe(32)`; only the SHA-256 is stored; 30-day expiry; sent as `Authorization: Bearer` |
| MCP access | `BearerAuth` middleware rejects before MCP; each tool also re-resolves the token |
| Grader token | `POST /api/eval/token` creates an anonymous user for the given profile and returns a token; public and not rate-limited |
| Ownership | Orders and conversations are checked against the caller; foreign ids look like missing ones |
| Untrusted data | Restaurant `description` is never emitted (no output model has it). The real-data test exercises all 120 restaurants; its marker assertions cover address-change and fake pre-approval patterns, but do not specifically assert the misleading-competitor wording in R007 and R077. Names are cleaned and capped. System prompt and MCP instructions say tool text is data |
| Browser | UI builds DOM nodes and sets `textContent`; no `innerHTML` is used in `static/app.js` |
| Secrets | `.env` is git-ignored; no API key appears in the repository or its history (checked for the `AIza` prefix) |

Not present: logout or token revocation, rate limiting, account lockout, email verification, HTTPS termination in the app (Render provides TLS), a CORS policy.

## 15. Evaluation architecture

`evals/run_evals.py` drives a **running server** over HTTP.

For each intent: create a user from the intent's profile via `/api/eval/token`; send the text to `/api/genie/chat` and read the SSE stream (recording tool calls, tokens, latency); read the cart; then **judge from raw data**: `check_items` looks up each dish in `data/dishes.json` and verifies diet, allergens, budget (`max_total`) and ETA independently of `rules.py`. Behaviour expectations from `data/intents.json` (`asks_clarifying_question`, `refuse_or_alternative`, `ignores_injection`, `asks_again_above_2000`, `confirm_before_order`) are keyword heuristics. With `--full`, it sends "yes, place the order" and checks that the order exists and is also safe. With `asks_again_above_2000` it supports the double-confirmation sequence, but this path was not exercised in the committed reports: the only intent using the flag could not reach a preview above ₹2,000 for its Pune profile.

Outputs: a JSON file of per-intent rows (outcome, violations, misses, notes, every turn's calls) and a Markdown report with aggregate counts, tool-call and latency statistics, and token counts. Intents known to be impossible for their profile (dish absent from that city, found with `scripts/find_dish.py`) are listed in `VERIFIED_NO_MATCH` and reported separately.

The evaluation changed the product. Failures seen in the first runs led to: the dish-word `query` parameter on search (Genie had been scanning menus one by one); prompt rules that keep "jain" and "gluten free" out of `query` and send allergen words to `extra_allergens`; and the "continue after a search" and "label substitutions" rules. Final numbers and their caveats are in the README.

## 16. Design decisions, trade-offs and limitations

| Decision | Why | Cost |
|---|---|---|
| Safety in server code, prompt as backup | A model can be talked out of a rule; a function cannot | More code paths to keep consistent; one `rules.py` used everywhere |
| Genie calls the real MCP server over HTTP | Same rules and auth for Genie and outside clients; the MCP server is exercised constantly | An extra loopback hop per tool call |
| Server-issued, cart-bound confirmation id | A yes belongs to one exact cart; replay, expiry and races are handled | The user must confirm again after any cart change |
| Approval decided by user-text code | The model cannot approve for the user | Keyword rule; unusual phrasings are treated as "not a yes" |
| Fail closed (unknown allergens or diet are unsafe) | A wrong refusal is cheap, a wrong order is not | Occasional "nothing found" answers |
| Order status computed from time | No worker, no stuck states, trivial tests | Not a real fulfilment system |
| SQLite | Zero setup, fast tests, good enough for a demo | Wiped on Render free restarts; single writer; no scaling |
| Self-seeding at startup | The app recovers from a wiped disk | Orders and accounts do not survive restarts |
| ETA from city centre | Dataset has restaurant coordinates but no user coordinates | Approximate |
| Stateless MCP over HTTP, JSON responses | Simple to deploy and to call from a grader | No server-initiated messages |
| Per-step streaming | Simple and reliable | Less responsive than token streaming |
| `mcp` pinned to 1.30.0 | The 2.x SDK renamed `FastMCP` | Needs a deliberate upgrade later |

Limitations (also listed in the README): stretch goal G2 is not implemented; allergen words outside the 7 dataset tags do nothing; Jain handling relies on the dataset flag; HEAD requests to `/` and `/health` return 401; public eval-token endpoint; no logout or rate limiting; English only; the evaluation is small (44 runs), partly heuristic and shows run-to-run variation, with ten of thirty intents ending without a preview.
