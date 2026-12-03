import "dotenv/config";
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createContext, runInContext } from "node:vm";
import { eq } from "drizzle-orm";
import { client, db } from "./index.js";
import {
  users,
  subjects,
  topics,
  questions,
  contentBlobs,
  attempts,
  reviewItems,
  communityPosts,
  communityComments,
  discussions,
  teacherNotes,
  notifications,
  classes,
  classMembers,
  classShares,
  classQuestionStats,
  studentDetails
} from "./schema.js";
import { hashPassword, initialsFromName } from "../lib/auth.js";
import { nowIso } from "../lib/response.js";

const __dirname = dirname(fileURLToPath(import.meta.url));
const frontendData = resolve(__dirname, "../../../excelerate/src/data.js");

function loadMockData() {
  const source = readFileSync(frontendData, "utf8");
  const sandbox = {};
  const context = createContext(sandbox);
  runInContext(`${source}\nthis.__export = {
    SUBJECTS, QUESTIONS, FIGURES, QUESTION_HISTORY, QUESTION_DISCUSSION,
    WALKTHROUGHS, ATTEMPTS, REVIEW_ITEMS, COMMUNITY_POSTS, TEACHER_NOTES,
    NOTIFICATIONS, CLASSES, PROFILES, CLASS_STUDENTS, CLASS_SHARED,
    CLASS_ATTEMPTS, STUDENT_DETAIL, CODE_WORKSPACES, ASSISTANT_PROMPTS
  };`, context);
  return sandbox.__export;
}

async function clearAll() {
  const tables = [
    "coach_messages",
    "student_details",
    "class_question_stats",
    "class_shares",
    "class_members",
    "classes",
    "notifications",
    "teacher_notes",
    "discussions",
    "community_likes",
    "community_comments",
    "community_posts",
    "review_items",
    "attempts",
    "content_blobs",
    "questions",
    "topics",
    "subjects",
    "users"
  ];
  for (const table of tables) {
    await client.execute(`DELETE FROM ${table}`);
  }
}

async function seed() {
  const data = loadMockData();
  await clearAll();

  const passwordHash = await hashPassword("password123");
  const createdAt = nowIso();

  const demoUsers = [
    {
      id: "user_student",
      email: "student@excelerate.app",
      passwordHash,
      name: data.PROFILES.student.name,
      role: "student",
      initials: data.PROFILES.student.initials,
      createdAt
    },
    {
      id: "user_teacher",
      email: "teacher@excelerate.app",
      passwordHash,
      name: data.PROFILES.teacher.name,
      role: "teacher",
      initials: data.PROFILES.teacher.initials,
      createdAt
    },
    {
      id: "user_reviewer",
      email: "reviewer@excelerate.app",
      passwordHash,
      name: data.PROFILES.reviewer.name,
      role: "reviewer",
      initials: data.PROFILES.reviewer.initials,
      createdAt
    }
  ];
  await db.insert(users).values(demoUsers);

  for (const subject of data.SUBJECTS) {
    await db.insert(subjects).values({
      id: subject.id,
      code: subject.code,
      name: subject.name
    });
    for (const topic of subject.topics) {
      await db.insert(topics).values({
        id: topic.id,
        subjectId: subject.id,
        name: topic.name,
        description: topic.description,
        questionCount: topic.questionCount,
        done: topic.done
      });
    }
  }

  for (const q of data.QUESTIONS) {
    await db.insert(questions).values({
      id: q.id,
      subjectId: q.subjectId,
      topicId: q.topicId,
      kind: q.kind,
      source: q.source || null,
      year: q.year ?? null,
      paper: q.paper ?? null,
      marks: q.marks,
      difficulty: q.difficulty,
      stem: q.stem,
      diagram: q.diagram ?? null,
      attempted: Boolean(q.attempted),
      awarded: q.awarded ?? null,
      markScheme: q.markScheme || [],
      answers: q.answers || null,
      feedback: q.feedback || null,
      workedSteps: q.workedSteps || null,
      published: true
    });
  }

  const blobEntries = [
    ...Object.entries(data.FIGURES || {}).map(([key, payload]) => ({
      key: `figure:${key}`,
      kind: "figure",
      payload
    })),
    ...Object.entries(data.WALKTHROUGHS || {}).map(([key, payload]) => ({
      key: `walkthrough:${key}`,
      kind: "walkthrough",
      payload
    })),
    ...Object.entries(data.QUESTION_HISTORY || {}).map(([key, payload]) => ({
      key: `history:${key}`,
      kind: "history",
      payload
    })),
    ...Object.entries(data.CODE_WORKSPACES || {}).map(([key, payload]) => ({
      key: `code:${key}`,
      kind: "code",
      payload
    })),
    {
      key: "assistant_prompts",
      kind: "prompts",
      payload: data.ASSISTANT_PROMPTS || []
    }
  ];
  if (blobEntries.length) await db.insert(contentBlobs).values(blobEntries);

  for (const attempt of data.ATTEMPTS || []) {
    await db.insert(attempts).values({
      id: attempt.id,
      userId: "user_student",
      questionId: attempt.questionId,
      answerText: null,
      fileName: null,
      awarded: attempt.awarded,
      total: attempt.total,
      markSchemeResult: null,
      feedback: null,
      createdAt: attempt.date || createdAt
    });
  }

  for (const item of data.REVIEW_ITEMS || []) {
    await db.insert(reviewItems).values({
      id: item.id,
      questionId: item.questionId,
      status: item.status,
      aiCheck: item.aiCheck || null,
      waiting: item.waiting || null,
      submittedBy: item.submittedBy || null,
      reasons: item.reasons || [],
      similarQuestionId: item.similarQuestionId || null,
      comment: item.comment || null
    });
  }

  for (const post of data.COMMUNITY_POSTS || []) {
    await db.insert(communityPosts).values({
      id: post.id,
      userId: null,
      authorName: post.author,
      subjectId: post.subjectId,
      topicId: post.topicId,
      questionId: post.questionId,
      snippet: post.snippet,
      solution: post.solution,
      code: post.code || null,
      likes: post.likes || 0,
      timeLabel: post.time || "Just now",
      createdAt
    });

    const list = post.commentList || [];
    let commentIndex = 0;
    for (const comment of list) {
      const commentId = `${post.id}_c${commentIndex++}`;
      await db.insert(communityComments).values({
        id: commentId,
        postId: post.id,
        parentId: null,
        authorName: comment.author,
        userId: null,
        text: comment.text,
        timeLabel: comment.time || "Just now",
        createdAt
      });
      for (const reply of comment.replies || []) {
        await db.insert(communityComments).values({
          id: `${commentId}_r${commentIndex++}`,
          postId: post.id,
          parentId: commentId,
          authorName: reply.author,
          userId: null,
          text: reply.text,
          timeLabel: reply.time || "Just now",
          createdAt
        });
      }
    }
  }

  for (const [questionId, thread] of Object.entries(data.QUESTION_DISCUSSION || {})) {
    let i = 0;
    for (const comment of thread) {
      const commentId = `disc_${questionId}_${i++}`;
      await db.insert(discussions).values({
        id: commentId,
        questionId,
        parentId: null,
        authorName: comment.author,
        userId: null,
        text: comment.text,
        timeLabel: comment.time || "Just now",
        createdAt
      });
      for (const reply of comment.replies || []) {
        await db.insert(discussions).values({
          id: `${commentId}_r${i++}`,
          questionId,
          parentId: commentId,
          authorName: reply.author,
          userId: null,
          text: reply.text,
          timeLabel: reply.time || "Just now",
          createdAt
        });
      }
    }
  }

  for (const note of data.TEACHER_NOTES || []) {
    await db.insert(teacherNotes).values({
      id: note.id,
      title: note.title,
      subjectId: note.subjectId,
      topicId: note.topicId,
      teacherName: note.teacher,
      teacherId: "user_teacher",
      timeLabel: note.time || "Today",
      isNew: Boolean(note.isNew),
      excerpt: note.excerpt,
      body: note.body || []
    });
  }

  for (const n of data.NOTIFICATIONS || []) {
    await db.insert(notifications).values({
      id: n.id,
      userId: null,
      audience: n.audience,
      text: n.text,
      timeLabel: n.time || "Today",
      unread: Boolean(n.unread),
      route: n.route
    });
  }

  for (const klass of data.CLASSES || []) {
    await db.insert(classes).values({
      id: klass.id,
      name: klass.name,
      code: klass.code,
      subjectId: klass.subjectId,
      teacherId: "user_teacher",
      studentCount: klass.students || 0
    });

    const members = data.CLASS_STUDENTS?.[klass.id] || [];
    for (let i = 0; i < members.length; i += 1) {
      const m = members[i];
      await db.insert(classMembers).values({
        id: `${klass.id}_m${i}`,
        classId: klass.id,
        name: m.name,
        progress: m.progress,
        lastActive: m.lastActive,
        userId: m.name === data.PROFILES.student.name ? "user_student" : null,
        sortIndex: i
      });
    }

    const shares = data.CLASS_SHARED?.[klass.id] || [];
    for (let i = 0; i < shares.length; i += 1) {
      const s = shares[i];
      await db.insert(classShares).values({
        id: `${klass.id}_s${i}`,
        classId: klass.id,
        type: s.type,
        title: s.title,
        detail: s.detail,
        noteId: s.noteId || null,
        questionIds: s.questionIds || null
      });
    }

    const stats = data.CLASS_ATTEMPTS?.[klass.id] || {};
    for (const [questionId, stat] of Object.entries(stats)) {
      await db.insert(classQuestionStats).values({
        classId: klass.id,
        questionId,
        attempts: stat.attempts,
        average: stat.average,
        distribution: stat.distribution || [],
        missed: stat.missed || []
      });
    }
  }

  for (const [key, detail] of Object.entries(data.STUDENT_DETAIL || {})) {
    const [classId, indexStr] = key.split(":");
    await db.insert(studentDetails).values({
      classId,
      memberIndex: Number(indexStr),
      attempts: detail.attempts || [],
      skills: detail.skills || []
    });
  }

  const userCount = (await db.select().from(users)).length;
  const questionCount = (await db.select().from(questions)).length;
  console.log(`Seeded ${userCount} users, ${questionCount} questions.`);
  console.log("Demo logins (password: password123):");
  console.log("  student@excelerate.app");
  console.log("  teacher@excelerate.app");
  console.log("  reviewer@excelerate.app");
}

seed().catch((err) => {
  console.error(err);
  process.exit(1);
});
