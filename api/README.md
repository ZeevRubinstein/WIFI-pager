# Standalone pager service

The service accepts UTF-8 pages with two to four alternative replies and stores the selected reply in SQLite. Each pager has a separate address, credential and FIFO inbox. Callers use the API directly; the service needs no agent integration. It renders text to 320 × 240 frames with Apple's CoreText, including mixed Hebrew and English. Build the renderer on the hosting Mac to match its CPU. The project supports macOS with Node 24 and the Apple command-line developer tools. Run one server process per database.

From the WIFI-pager directory:

~~~sh
clang -fobjc-arc -framework Foundation -framework CoreText -framework CoreGraphics api/render.m -o api/pager-render
node verify/api.mjs
node verify/https.mjs
node --test api/tests/*.test.mjs
node verify/fleet.mjs
~~~

## Configure five pagers

Create a new private directory outside the project and all fabrication bundles:

~~~sh
node api/init-fleet.mjs /path/to/private/pager-credentials
~~~

This generates a caller secret in `caller-token.txt` and five separate device secrets in `devices.json`. The directory has owner-only permissions; the helper refuses to overwrite an existing directory and does not print secrets. Device IDs are `pager-1` through `pager-5`. The file is an array of objects with `id` and `token` fields. IDs remain stable when credentials rotate.

Supply the contents of `caller-token.txt` as `CALLER_TOKEN`, the absolute path of `devices.json` as `DEVICES_FILE`, and a persistent SQLite file path as `DB`. For example, after replacing the paths:

~~~sh
CALLER_TOKEN="$(cat /path/to/private/pager-credentials/caller-token.txt)" \
DEVICES_FILE=/path/to/private/pager-credentials/devices.json \
DB=/path/to/private/pages.sqlite node api/server.ts
~~~

Use the caller secret only for creating pages, listing recipient IDs and retrieving replies. Provision each physical pager with only its own `token`, the shared HTTPS URL and CA certificate using `firmware/provision.py`. The device API determines the inbox from that credential; a pager cannot select another recipient by sending an ID. Wi-Fi credentials stay in the device provisioning workflow and are not needed by the backend.

To rotate a credential, replace that device's token in the private file, restart the service and provision the new token on that pager. Keep its ID unchanged to preserve inbox ownership. Removing an entry and restarting revokes that credential; existing pages remain visible to the caller. The caller credential has access to all five inboxes and must not be put on a pager.

## Reach the service from home, work or a hotspot

The pager needs a DNS name reachable from all three networks, an HTTPS server certificate for that name and the trusted root CA on the device. For direct HTTPS on a reachable host, point `TLS_CERT` at the full certificate chain and `TLS_KEY` at its private key, set `BIND=0.0.0.0` and set `PORT` to the intended listening port. Start with `node api/server.ts`. A typical URL to provision is `https://pager.example.org:8787`; replace the hostname and port with those of the actual deployment. Direct HTTPS needs both certificate files. Alternatively, run the default loopback listener behind your own HTTPS reverse proxy. Reachability from the iPhone hotspot requires routing to the deployed host. Leaving a server on the home LAN with private DNS alone does not provide that route.

Use a real submission and returned ID to test both credentials. This shell example assumes `BASE` contains the actual HTTPS URL. Replace `PAGE_ID` in the second command with the ID returned by the first. Each distinct request needs its own idempotency key.

~~~sh
curl --fail-with-body "$BASE/pages" -H "Authorization: Bearer $CALLER_TOKEN" -H 'Content-Type: application/json' -H 'Idempotency-Key: pager-example-001' --data '{"deviceId":"pager-1","title":"Agent X","body":"Agent X requests access to the data grid.","choices":["Enable access","Prevent access"]}'
curl --fail-with-body "$BASE/pages/PAGE_ID" -H "Authorization: Bearer $CALLER_TOKEN"
~~~

| Operation | Success response |
|---|---|
| GET /devices (caller) | Configured recipient IDs; never credentials |
| POST /pages (caller) | Requires `deviceId`; 201 with page ID, or 200 on replay of the same recipient, idempotency key and payload |
| GET /device/next (device) | This device's oldest pending ID, frame count and number of alternatives, or an empty object |
| GET /device/pages/{id}/screens/{index} (device) | 9,600 bytes, monochrome 320 × 240, most significant bit first. Choice frames follow all reading frames. |
| PUT /device/pages/{id}/reply (device), body `{"index":1}` | 200 when saved or replayed with the same index, 409 for a different answer to a completed page |
| GET /pages/{id} (caller) | Recipient `deviceId`, original text, pending or answered status, zero-based answer index and full reply text |

Cross-device screen reads and replies return 404. Caller and device credentials are separate roles; using the wrong role returns 401. Unknown or omitted recipients return 400. Idempotency keys are scoped to each recipient, so the same key can be used for different pagers. If rendering is busy, creation returns 503 with `Retry-After: 1`; retry with the same key and unchanged payload. Two concurrent conflicting replies cannot overwrite each other.

## Upgrade an existing single queue

Back up the database while the old service is stopped. When starting with `DEVICES_FILE`, set `LEGACY_DEVICE_ID` to the configured recipient that should own the old queue. Startup refuses to migrate a populated old database without this explicit assignment. The conversion preserves IDs, ordering, idempotency keys and completed answers in a transaction. Old version-zero pending cards are rerendered for the confirmation UI; a rendering failure rolls the conversion back. Once converted, the setting is no longer needed.

For compatibility, an installation still using `DEVICE_TOKEN` instead of `DEVICES_FILE` has a single implicit recipient `pager-1`; old caller requests without `deviceId` continue to work in that mode. Do not set both configuration methods. The five-pager deployment uses `DEVICES_FILE` and explicit recipients.

The [recorded integration run](../verify/runs/2026-12-03-five-device-backend/report.json) covers the real renderer, HTTP, TLS, SQLite, all twenty cross-device pairs, concurrent retries/replies, process-kill persistence, rotation, revocation and migration. It does not execute the ESP32 firmware or establish the five-second radio-to-screen target. `service.mjs` separates request/storage logic from the Mac listener; Cloudflare deployment still requires a portable renderer and storage adapter.
