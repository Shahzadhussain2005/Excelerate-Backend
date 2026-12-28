import { fail } from "../lib/response.js";

export async function errorHandler(err, c) {
  console.error("[api]", err);
  if (err?.name === "ZodError") {
    return fail("Validation failed", 400, err.errors);
  }
  return fail(err?.message || "Internal server error", err?.status || 500);
}
