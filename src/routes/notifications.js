import { Hono } from "hono";
import { and, eq, or, isNull } from "drizzle-orm";
import { db } from "../db/index.js";
import { notifications } from "../db/schema.js";
import { ok } from "../lib/response.js";
import { requireAuth } from "../middleware/auth.js";

const routes = new Hono();

function mapNote(row) {
  return {
    id: row.id,
    audience: row.audience,
    text: row.text,
    time: row.timeLabel,
    unread: Boolean(row.unread),
    route: row.route
  };
}

routes.get("/", requireAuth, async (c) => {
  const user = c.get("user");
  const rows = await db.select().from(notifications);
  const filtered = rows.filter(
    (n) => n.audience === user.role && (n.userId == null || n.userId === user.id)
  );
  return ok(filtered.map(mapNote));
});

routes.post("/read-all", requireAuth, async (c) => {
  const user = c.get("user");
  const rows = await db.select().from(notifications);
  for (const n of rows) {
    if (n.audience === user.role && (n.userId == null || n.userId === user.id) && n.unread) {
      await db.update(notifications).set({ unread: false }).where(eq(notifications.id, n.id));
    }
  }
  return ok({ updated: true });
});

routes.post("/:id/read", requireAuth, async (c) => {
  await db.update(notifications).set({ unread: false }).where(eq(notifications.id, c.req.param("id")));
  return ok({ updated: true });
});

export default routes;
