// Photon WhatsApp bridge for the sayhitobai backend.
//
// Photon's send SDK is TypeScript and speaks gRPC to their gateway, so the
// Python service talks to this instead of reimplementing their transport. Two
// endpoints, no framework:
//
//   POST /send     { to, text }              -> one WhatsApp message
//   POST /webhook  <photon event>            -> forwarded to the backend
//   GET  /health
//
// Without credentials it runs in DRY MODE: messages are appended to
// photon-outbox.jsonl and logged, so the whole coordination flow can be built
// and tested before an account exists. Set PHOTON_DRY=0 to send for real.
//
//   PHOTON_ACCESS_TOKEN, PHOTON_PHONE_NUMBER_ID, PHOTON_APP_SECRET
//   SAYHITOBAI_PHOTON_WEBHOOK   backend URL that receives household replies
//   PHOTON_PORT (default 8788)

import { createServer } from "node:http";
import { appendFile } from "node:fs/promises";

const PORT = Number(process.env.PHOTON_PORT || 8788);
const ACCESS_TOKEN = process.env.PHOTON_ACCESS_TOKEN || process.env.WA_ACCESS_TOKEN || "";
const PHONE_NUMBER_ID = process.env.PHOTON_PHONE_NUMBER_ID || process.env.WA_PHONE_NUMBER_ID || "";
const APP_SECRET = process.env.PHOTON_APP_SECRET || process.env.WA_APP_SECRET || "";
const FORWARD_URL = process.env.SAYHITOBAI_PHOTON_WEBHOOK || "";
const OUTBOX = process.env.PHOTON_OUTBOX || "photon-outbox.jsonl";

const configured = Boolean(ACCESS_TOKEN && PHONE_NUMBER_ID && APP_SECRET);
const dry = process.env.PHOTON_DRY ? process.env.PHOTON_DRY !== "0" : !configured;

let client = null;
if (!dry) {
  const { createClient } = await import("@photon-ai/whatsapp-business");
  client = createClient({
    accessToken: ACCESS_TOKEN,
    phoneNumberId: PHONE_NUMBER_ID,
    appSecret: APP_SECRET,
  });
}

const json = (res, status, body) => {
  const payload = JSON.stringify(body);
  res.writeHead(status, { "content-type": "application/json", "content-length": Buffer.byteLength(payload) });
  res.end(payload);
};

const readBody = (req) =>
  new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 1_000_000) reject(new Error("body too large"));
    });
    req.on("end", () => resolve(raw));
    req.on("error", reject);
  });

async function send(to, text) {
  if (dry) {
    const record = { at: new Date().toISOString(), to, text, mode: "dry" };
    await appendFile(OUTBOX, JSON.stringify(record) + "\n");
    console.log(`[photon dry] -> ${to}: ${text.split("\n")[0]}`);
    return { messageId: `dry_${Date.now()}`, messageStatus: "dry_run" };
  }
  const result = await client.messages.send({ to, text });
  return { messageId: result.messageId, messageStatus: result.messageStatus };
}

const server = createServer(async (req, res) => {
  try {
    if (req.method === "GET" && req.url === "/health") {
      return json(res, 200, { ok: true, mode: dry ? "dry" : "live", configured });
    }

    if (req.method === "POST" && req.url === "/send") {
      const body = JSON.parse((await readBody(req)) || "{}");
      if (!body.to || !body.text) return json(res, 422, { error: "to and text are required" });
      const sent = await send(body.to, body.text);
      return json(res, 200, { ok: true, ...sent, mode: dry ? "dry" : "live" });
    }

    if (req.method === "POST" && req.url === "/webhook") {
      const body = JSON.parse((await readBody(req)) || "{}");
      if (FORWARD_URL) {
        await fetch(FORWARD_URL, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(body),
        }).catch((error) => console.error("[photon] forward failed:", error.message));
      }
      return json(res, 200, { ok: true });
    }

    return json(res, 404, { error: "not found" });
  } catch (error) {
    console.error("[photon] error:", error.message);
    return json(res, 500, { error: error.message });
  }
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`photon bridge on 127.0.0.1:${PORT} (${dry ? "dry" : "live"})`);
});
