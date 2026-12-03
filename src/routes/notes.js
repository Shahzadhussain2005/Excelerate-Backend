import { Hono } from "hono";
import { z } from "zod";
import { db } from "../db/index.js";
import { teacherNotes } from "../db/schema.js";
import { ok, nowIso, id } from "../lib/response.js";
import { requireAuth, requireRole } from "../middleware/auth.js";

const notes = new Hono();

function mapNote(row) {
  return {
    id: row.id,
    title: row.title,
    subjectId: row.subjectId,
    topicId: row.topicId,
    teacher: row.teacherName,
    time: row.timeLabel,
    isNew: Boolean(row.isNew),
    excerpt: row.excerpt,
    body: row.body || []
  };
}

notes.get("/", async (c) => {
  const rows = await db.select().from(teacherNotes);
  return ok(rows.map(mapNote));
});

notes.post("/", requireAuth, requireRole("teacher"), async (c) => {
  const user = c.get("user");
  const body = z
    .object({
      title: z.string().min(1),
      subjectId: z.string().min(1),
      topicId: z.string().min(1),
      excerpt: z.string().min(1),
      body: z.array(z.string()).default([])
    })
    .parse(await c.req.json());

  const row = {
    id: id("note"),
    title: body.title,
    subjectId: body.subjectId,
    topicId: body.topicId,
    teacherName: user.name,
    teacherId: user.id,
    timeLabel: "Just now",
    isNew: true,
    excerpt: body.excerpt,
    body: body.body
  };
  await db.insert(teacherNotes).values(row);
  return ok(mapNote(row), 201);
});

export default notes;
