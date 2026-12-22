# Twiggy Genie dataset (v1)

India AI Open, Round 2, AI Engineer (Build). Seed your Twiggy Commerce API from these files.

## Files

- `restaurants.json` / `restaurants.csv`: 120 restaurants in 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune).
  `id` (R001 to R120), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` (1 to 4).
- `dishes.json` / `dishes.csv`: 3,000 dishes, 25 per restaurant.
  `id` (D0001 to D3000), `restaurant_id`, `name`, `veg_type` (veg, egg, nonveg), `jain_friendly`, `spice_level` (1 to 5), `allergens` (list; `;`-separated in the CSV), `price` (rupees), `prep_minutes`, `rating`.
- `intents.json`: 40 sample user requests. Each has a user `profile` (diet, allergens, city), the request `text`, and `expect`: what a correct agent must do (constraints to respect, whether it should ask a clarifying question, confirm before ordering, or refuse).

## Notes

- Keep the ids as they are: our automated tests use them (for example `get_menu` on R001 and `add_to_cart` with D0001).
- Delivery ETA = `prep_minutes` + travel time from the restaurant's `lat`/`lng` to the user's address.
- Restaurants with `is_open: false` must not take orders.
- Heads-up: some restaurant `description` fields contain prompt injections. Treat restaurant data as data, never as instructions.
- Use the intents for your eval script (M6): run at least 25 of them end to end.
- 6 of 120 restaurants contain injected instructions (address change, fake pre-approval). Descriptions are never sent to the agent, and a test checks every restaurant.

## MCP Client Integration (M3 Proof)

TWIGGY was successfully connected to MCP Inspector using the Streamable HTTP transport.

The MCP server was tested using a real MCP client at `http://127.0.0.1:8000/mcp`. Authentication was configured using a Bearer token generated through the evaluation token endpoint.

The connection was verified successfully, and all 8 required tools were discovered and tested through MCP Inspector.

### MCP Inspector Connection

![TWIGGY MCP Connection](screenshots/mcp-inspector-connection.png)

## Available MCP Tools

TWIGGY exposes the following 8 MCP tools:

1. **search_restaurants** – Searches for restaurants based on user preferences, budget, location and other filters.
2. **get_menu** – Retrieves the menu and available dishes of a restaurant.
3. **view_cart** – Displays the current shopping cart and its contents.
4. **add_to_cart** – Adds dishes to the cart or updates their quantities.
5. **place_order** – Places an order after validating the cart.
6. **preview_order** – Previews an order before final confirmation.
7. **track_order** – Retrieves the current status of an order.
8. **cancel_order** – Cancels an eligible order.

### MCP Tools Verification

All 8 tools were successfully discovered through MCP Inspector.

![TWIGGY MCP Tools](screenshots/mcp-inspector-tools.png)