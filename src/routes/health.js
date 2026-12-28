import { Hono } from "hono";
import { ok } from "../lib/response.js";

const health = new Hono();

health.get("/", (c) => ok({ status: "ok", service: "excelerate-api", time: new Date().toISOString() }));

export default health;
