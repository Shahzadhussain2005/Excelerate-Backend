import "dotenv/config";
import { client } from "./index.js";

const statements = [
  `CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    initials TEXT NOT NULL,
    created_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS subjects (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    name TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS topics (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    question_count INTEGER NOT NULL DEFAULT 0,
    done INTEGER NOT NULL DEFAULT 0
  )`,
  `CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    source TEXT,
    year INTEGER,
    paper INTEGER,
    marks INTEGER NOT NULL,
    difficulty TEXT NOT NULL,
    stem TEXT NOT NULL,
    diagram TEXT,
    attempted INTEGER NOT NULL DEFAULT 0,
    awarded INTEGER,
    mark_scheme TEXT NOT NULL,
    answers TEXT,
    feedback TEXT,
    worked_steps TEXT,
    published INTEGER NOT NULL DEFAULT 1
  )`,
  `CREATE TABLE IF NOT EXISTS content_blobs (
    key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS attempts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    answer_text TEXT,
    file_name TEXT,
    awarded INTEGER NOT NULL,
    total INTEGER NOT NULL,
    mark_scheme_result TEXT,
    feedback TEXT,
    created_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS review_items (
    id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    status TEXT NOT NULL,
    ai_check TEXT,
    waiting TEXT,
    submitted_by TEXT,
    reasons TEXT,
    similar_question_id TEXT,
    comment TEXT
  )`,
  `CREATE TABLE IF NOT EXISTS community_posts (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    author_name TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    snippet TEXT NOT NULL,
    solution TEXT NOT NULL,
    code TEXT,
    likes INTEGER NOT NULL DEFAULT 0,
    time_label TEXT NOT NULL,
    created_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS community_comments (
    id TEXT PRIMARY KEY,
    post_id TEXT NOT NULL,
    parent_id TEXT,
    author_name TEXT NOT NULL,
    user_id TEXT,
    text TEXT NOT NULL,
    time_label TEXT NOT NULL,
    created_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS community_likes (
    user_id TEXT NOT NULL,
    post_id TEXT NOT NULL,
    PRIMARY KEY (user_id, post_id)
  )`,
  `CREATE TABLE IF NOT EXISTS discussions (
    id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    parent_id TEXT,
    author_name TEXT NOT NULL,
    user_id TEXT,
    text TEXT NOT NULL,
    time_label TEXT NOT NULL,
    created_at TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS teacher_notes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    teacher_name TEXT NOT NULL,
    teacher_id TEXT,
    time_label TEXT NOT NULL,
    is_new INTEGER NOT NULL DEFAULT 1,
    excerpt TEXT NOT NULL,
    body TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    audience TEXT NOT NULL,
    text TEXT NOT NULL,
    time_label TEXT NOT NULL,
    unread INTEGER NOT NULL DEFAULT 1,
    route TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS classes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    subject_id TEXT NOT NULL,
    teacher_id TEXT,
    student_count INTEGER NOT NULL DEFAULT 0
  )`,
  `CREATE TABLE IF NOT EXISTS class_members (
    id TEXT PRIMARY KEY,
    class_id TEXT NOT NULL,
    name TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    last_active TEXT NOT NULL,
    user_id TEXT,
    sort_index INTEGER NOT NULL DEFAULT 0
  )`,
  `CREATE TABLE IF NOT EXISTS class_shares (
    id TEXT PRIMARY KEY,
    class_id TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    note_id TEXT,
    question_ids TEXT
  )`,
  `CREATE TABLE IF NOT EXISTS class_question_stats (
    class_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    average REAL NOT NULL,
    distribution TEXT NOT NULL,
    missed TEXT NOT NULL,
    PRIMARY KEY (class_id, question_id)
  )`,
  `CREATE TABLE IF NOT EXISTS student_details (
    class_id TEXT NOT NULL,
    member_index INTEGER NOT NULL,
    attempts TEXT NOT NULL,
    skills TEXT NOT NULL,
    PRIMARY KEY (class_id, member_index)
  )`,
  `CREATE TABLE IF NOT EXISTS coach_messages (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    question_id TEXT,
    file_name TEXT,
    created_at TEXT NOT NULL
  )`
];

async function migrate() {
  for (const sql of statements) {
    await client.execute(sql);
  }
  console.log(`Migrated ${statements.length} tables.`);
}

migrate().catch((err) => {
  console.error(err);
  process.exit(1);
});
