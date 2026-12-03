/** Ensure the demo student account exists (idempotent). */
import { eq } from "drizzle-orm";
import { db } from "../src/db/index.js";
import { users } from "../src/db/schema.js";
import { hashPassword, initialsFromName } from "../src/lib/auth.js";
import { nowIso } from "../src/lib/response.js";

const DEMO = {
  id: "user_student",
  email: "student@excelerate.app",
  password: "password123",
  name: "Alex Student",
  role: "student"
};

async function main() {
  const passwordHash = await hashPassword(DEMO.password);
  const existing = await db.select().from(users).where(eq(users.email, DEMO.email)).limit(1);
  if (existing[0]) {
    await db
      .update(users)
      .set({
        passwordHash,
        name: DEMO.name,
        role: DEMO.role,
        initials: initialsFromName(DEMO.name)
      })
      .where(eq(users.id, existing[0].id));
    console.log("Updated demo user:", DEMO.email);
  } else {
    await db.insert(users).values({
      id: DEMO.id,
      email: DEMO.email,
      passwordHash,
      name: DEMO.name,
      role: DEMO.role,
      initials: initialsFromName(DEMO.name),
      createdAt: nowIso()
    });
    console.log("Created demo user:", DEMO.email);
  }
  console.log("Password:", DEMO.password);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
