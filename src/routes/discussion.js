import { Hono } from "hono";
import { z } from "zod";
import { eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { discussions, questions } from "../db/schema.js";
import { ok, fail, nowIso, id } from "../lib/response.js";
import { requireAuth } from "../middleware/auth.js";

const discussion = new Hono();

function shapeThread(rows) {
  const roots = rows.filter((r) => !r.parentId);
  return roots.map((root) => ({
    id: root.id,
    author: root.authorName,
    text: root.text,
    time: root.timeLabel,
    replies: rows
      .filter((r) => r.parentId === root.id)
      .map((r) => ({
        id: r.id,
        author: r.authorName,
        text: r.text,
        time: r.timeLabel
      }))
  }));
}

discussion.get("/:id/discussion", async (c) => {
  const questionId = c.req.param("id");
  const rows = await db.select().from(discussions).where(eq(discussions.questionId, questionId));
  return ok(shapeThread(rows));
});

discussion.post("/:id/discussion", requireAuth, async (c) => {
  const user = c.get("user");
  const questionId = c.req.param("id");
  const body = z.object({ text: z.string().min(1), parentId: z.string().optional() }).parse(await c.req.json());

  const q = await db.select().from(questions).where(eq(questions.id, questionId)).limit(1);
  if (!q[0]) return fail("Question not found", 404);

  await db.insert(discussions).values({
    id: id("disc"),
    questionId,
    parentId: body.parentId || null,
    authorName: user.name,
    userId: user.id,
    text: body.text,
    timeLabel: "Just now",
    createdAt: nowIso()
  });

  const rows = await db.select().from(discussions).where(eq(discussions.questionId, questionId));
  return ok(shapeThread(rows), 201);
});

export default discussion;
