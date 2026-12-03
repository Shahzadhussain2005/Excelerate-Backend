import { verifyToken, publicUser } from "../lib/auth.js";
import { fail } from "../lib/response.js";
import { db } from "../db/index.js";
import { users } from "../db/schema.js";
import { eq } from "drizzle-orm";

export async function optionalAuth(c, next) {
  const header = c.req.header("Authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : null;
  if (token) {
    try {
      const payload = await verifyToken(token);
      const rows = await db.select().from(users).where(eq(users.id, payload.sub)).limit(1);
      if (rows[0]) c.set("user", publicUser(rows[0]));
    } catch {
      // ignore invalid token for optional auth
    }
  }
  await next();
}

export async function requireAuth(c, next) {
  const header = c.req.header("Authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : null;
  if (!token) return fail("Authentication required", 401);
  try {
    const payload = await verifyToken(token);
    const rows = await db.select().from(users).where(eq(users.id, payload.sub)).limit(1);
    if (!rows[0]) return fail("User not found", 401);
    c.set("user", publicUser(rows[0]));
  } catch {
    return fail("Invalid or expired token", 401);
  }
  await next();
}

export function requireRole(...roles) {
  return async (c, next) => {
    const user = c.get("user");
    if (!user) return fail("Authentication required", 401);
    if (!roles.includes(user.role)) return fail("Forbidden", 403);
    await next();
  };
}
