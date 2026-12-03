import { Hono } from "hono";
import { z } from "zod";
import { eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { users } from "../db/schema.js";
import {
  hashPassword,
  verifyPassword,
  signToken,
  publicUser,
  initialsFromName
} from "../lib/auth.js";
import { ok, fail, nowIso, id } from "../lib/response.js";
import { requireAuth } from "../middleware/auth.js";

const auth = new Hono();

const registerSchema = z.object({
  email: z.string().email(),
  password: z.string().min(6),
  name: z.string().min(1).optional(),
  role: z.enum(["student", "teacher"]).default("student")
});

const loginSchema = z.object({
  email: z.string().email(),
  password: z.string().min(1)
});

auth.post("/register", async (c) => {
  const body = registerSchema.parse(await c.req.json());
  const existing = await db.select().from(users).where(eq(users.email, body.email.toLowerCase())).limit(1);
  if (existing[0]) return fail("Email already registered", 409);

  const name = body.name || body.email.split("@")[0];
  const row = {
    id: id("user"),
    email: body.email.toLowerCase(),
    passwordHash: await hashPassword(body.password),
    name,
    role: body.role,
    initials: initialsFromName(name),
    createdAt: nowIso()
  };
  await db.insert(users).values(row);
  const user = publicUser(row);
  const token = await signToken({ sub: user.id, role: user.role });
  return ok({ token, user }, 201);
});

auth.post("/login", async (c) => {
  const body = loginSchema.parse(await c.req.json());
  const rows = await db.select().from(users).where(eq(users.email, body.email.toLowerCase())).limit(1);
  const row = rows[0];
  if (!row || !(await verifyPassword(body.password, row.passwordHash))) {
    return fail("Invalid email or password", 401);
  }
  const user = publicUser(row);
  const token = await signToken({ sub: user.id, role: user.role });
  return ok({ token, user });
});

auth.get("/me", requireAuth, async (c) => ok({ user: c.get("user") }));

auth.patch("/me", requireAuth, async (c) => {
  const body = z
    .object({
      name: z.string().min(1).optional(),
      email: z.string().email().optional()
    })
    .parse(await c.req.json());

  const user = c.get("user");
  const patch = {};
  if (body.name) {
    patch.name = body.name;
    patch.initials = initialsFromName(body.name);
  }
  if (body.email) {
    const clash = await db
      .select()
      .from(users)
      .where(eq(users.email, body.email.toLowerCase()))
      .limit(1);
    if (clash[0] && clash[0].id !== user.id) return fail("Email already in use", 409);
    patch.email = body.email.toLowerCase();
  }
  if (!Object.keys(patch).length) return fail("Nothing to update");

  await db.update(users).set(patch).where(eq(users.id, user.id));
  const rows = await db.select().from(users).where(eq(users.id, user.id)).limit(1);
  return ok({ user: publicUser(rows[0]) });
});

export default auth;
