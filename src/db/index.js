import { createClient } from "@libsql/client";
import { drizzle } from "drizzle-orm/libsql";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as schema from "./schema.js";

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, "../..");

function resolveDbUrl(url) {
  if (!url || url === "file:local.db") {
    return `file:${resolve(root, "local.db")}`;
  }
  if (url.startsWith("file:") && !url.startsWith("file:/") && !url.startsWith("file:./") && !url.includes(":\\")) {
    const name = url.slice("file:".length);
    return `file:${resolve(root, name)}`;
  }
  return url;
}

const url = resolveDbUrl(process.env.DATABASE_URL || "file:local.db");
const authToken = process.env.TURSO_AUTH_TOKEN;

export const client = createClient(
  authToken ? { url, authToken } : { url }
);

export const db = drizzle(client, { schema });
