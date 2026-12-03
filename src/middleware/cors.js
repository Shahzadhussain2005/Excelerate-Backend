import { cors } from "hono/cors";

function isLocalDevOrigin(origin) {
  if (!origin) return true;
  if (origin === "null") return true;
  try {
    const host = new URL(origin).hostname;
    return host === "localhost" || host === "127.0.0.1" || host === "[::1]";
  } catch {
    return false;
  }
}

export function corsMiddleware() {
  const configured = (process.env.CORS_ORIGINS || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const allowAll = configured.includes("*") || process.env.CORS_ALLOW_ALL === "1";

  return cors({
    origin: (origin) => {
      if (allowAll) return origin || "*";
      if (!origin) return "*";
      if (origin === "null") return "null";
      if (configured.includes(origin)) return origin;
      if (isLocalDevOrigin(origin)) return origin;
      if (/\.github\.io$/i.test(origin)) return origin;
      return configured[0] || origin;
    },
    allowMethods: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allowHeaders: ["Content-Type", "Authorization", "X-Requested-With"],
    credentials: true,
    maxAge: 86400
  });
}
