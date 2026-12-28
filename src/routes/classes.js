import { Hono } from "hono";
import { z } from "zod";
import { and, eq } from "drizzle-orm";
import { db } from "../db/index.js";
import {
  classes,
  classMembers,
  classShares,
  classQuestionStats,
  studentDetails,
  notifications,
  questions
} from "../db/schema.js";
import { ok, fail, nowIso, id } from "../lib/response.js";
import { requireAuth, requireRole } from "../middleware/auth.js";

const routes = new Hono();

function classCode() {
  const part = Math.random().toString(36).slice(2, 6).toUpperCase();
  return `CL-${part}`;
}

routes.get("/", requireAuth, async (c) => {
  const rows = await db.select().from(classes);
  return ok(
    rows.map((row) => ({
      id: row.id,
      name: row.name,
      code: row.code,
      students: row.studentCount,
      subjectId: row.subjectId
    }))
  );
});

routes.post("/", requireAuth, requireRole("teacher"), async (c) => {
  const user = c.get("user");
  const body = z
    .object({
      name: z.string().min(1),
      subjectId: z.string().min(1)
    })
    .parse(await c.req.json());

  const row = {
    id: id("class"),
    name: body.name,
    code: classCode(),
    subjectId: body.subjectId,
    teacherId: user.id,
    studentCount: 0
  };
  await db.insert(classes).values(row);
  return ok(
    {
      id: row.id,
      name: row.name,
      code: row.code,
      students: 0,
      subjectId: row.subjectId
    },
    201
  );
});

routes.get("/:id", requireAuth, async (c) => {
  const rows = await db.select().from(classes).where(eq(classes.id, c.req.param("id"))).limit(1);
  if (!rows[0]) return fail("Class not found", 404);
  const row = rows[0];
  const members = await db
    .select()
    .from(classMembers)
    .where(eq(classMembers.classId, row.id));
  const shares = await db.select().from(classShares).where(eq(classShares.classId, row.id));
  const stats = await db
    .select()
    .from(classQuestionStats)
    .where(eq(classQuestionStats.classId, row.id));

  return ok({
    id: row.id,
    name: row.name,
    code: row.code,
    students: row.studentCount,
    subjectId: row.subjectId,
    members: members
      .sort((a, b) => a.sortIndex - b.sortIndex)
      .map((m) => ({
        name: m.name,
        progress: m.progress,
        lastActive: m.lastActive
      })),
    shared: shares.map((s) => ({
      type: s.type,
      title: s.title,
      detail: s.detail,
      noteId: s.noteId || undefined,
      questionIds: s.questionIds || undefined
    })),
    questionStats: Object.fromEntries(
      stats.map((s) => [
        s.questionId,
        {
          attempts: s.attempts,
          average: s.average,
          distribution: s.distribution,
          missed: s.missed
        }
      ])
    )
  });
});

routes.get("/:id/students", requireAuth, async (c) => {
  const members = await db
    .select()
    .from(classMembers)
    .where(eq(classMembers.classId, c.req.param("id")));
  return ok(
    members
      .sort((a, b) => a.sortIndex - b.sortIndex)
      .map((m) => ({ name: m.name, progress: m.progress, lastActive: m.lastActive }))
  );
});

routes.get("/:id/students/:index", requireAuth, async (c) => {
  const classId = c.req.param("id");
  const index = Number(c.req.param("index"));
  const members = await db.select().from(classMembers).where(eq(classMembers.classId, classId));
  const member = members.sort((a, b) => a.sortIndex - b.sortIndex)[index];
  if (!member) return fail("Student not found", 404);

  const detailRows = await db
    .select()
    .from(studentDetails)
    .where(and(eq(studentDetails.classId, classId), eq(studentDetails.memberIndex, index)))
    .limit(1);

  return ok({
    name: member.name,
    progress: member.progress,
    lastActive: member.lastActive,
    attempts: detailRows[0]?.attempts || [],
    skills: detailRows[0]?.skills || []
  });
});

routes.get("/:id/questions/:questionId/insight", requireAuth, async (c) => {
  const classId = c.req.param("id");
  const questionId = c.req.param("questionId");
  const rows = await db
    .select()
    .from(classQuestionStats)
    .where(
      and(eq(classQuestionStats.classId, classId), eq(classQuestionStats.questionId, questionId))
    )
    .limit(1);
  if (!rows[0]) return fail("Insight not found", 404);
  const q = await db.select().from(questions).where(eq(questions.id, questionId)).limit(1);
  return ok({
    question: q[0]
      ? {
          id: q[0].id,
          stem: q[0].stem,
          marks: q[0].marks,
          markScheme: q[0].markScheme
        }
      : null,
    attempts: rows[0].attempts,
    average: rows[0].average,
    distribution: rows[0].distribution,
    missed: rows[0].missed
  });
});

routes.post("/:id/share", requireAuth, requireRole("teacher"), async (c) => {
  const user = c.get("user");
  const classId = c.req.param("id");
  const body = z
    .object({
      type: z.enum(["note", "questions"]),
      title: z.string().min(1),
      noteId: z.string().optional(),
      questionIds: z.array(z.string()).optional(),
      body: z.string().optional()
    })
    .parse(await c.req.json());

  const klass = await db.select().from(classes).where(eq(classes.id, classId)).limit(1);
  if (!klass[0]) return fail("Class not found", 404);

  const detail =
    body.type === "note"
      ? `${user.name} · Just now`
      : `${(body.questionIds || []).length} questions · Just now`;

  const row = {
    id: id("share"),
    classId,
    type: body.type,
    title: body.title,
    detail,
    noteId: body.noteId || null,
    questionIds: body.questionIds || null
  };
  await db.insert(classShares).values(row);

  await db.insert(notifications).values({
    id: id("n"),
    userId: null,
    audience: "student",
    text: `${user.name} shared “${body.title}” with ${klass[0].name}`,
    timeLabel: "Just now",
    unread: true,
    route: `/class/${classId}`,
  });

  return ok(
    {
      type: row.type,
      title: row.title,
      detail: row.detail,
      noteId: row.noteId || undefined,
      questionIds: row.questionIds || undefined
    },
    201
  );
});

export default routes;
