import { expect } from "@playwright/test";
import { validateSupabaseUrl, validateLocalUrl } from "./env-guard.js";

export default async function globalSetup() {
  const supabaseUrl = validateSupabaseUrl(process.env.SUPABASE_URL);
  const apiUrl = validateLocalUrl("API_URL", process.env.API_URL);
  const frontendUrl = validateLocalUrl("FRONTEND_URL", process.env.FRONTEND_URL);

  const anonKey = process.env.SUPABASE_ANON_KEY;
  const email = process.env.TEST_USER_EMAIL;
  const password = process.env.TEST_USER_PASSWORD;
  if (!anonKey || !email || !password) {
    throw new Error("SUPABASE_ANON_KEY, TEST_USER_EMAIL and TEST_USER_PASSWORD are required");
  }

  const signIn = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      Authorization: `Bearer ${anonKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });
  if (!signIn.ok) {
    throw new Error(`Supabase sign-in failed (${signIn.status})`);
  }
  const signInBody = await signIn.json() as { access_token?: string };
  if (!signInBody.access_token) {
    throw new Error("Supabase sign-in returned no access token");
  }

  const verify = await fetch(`${apiUrl}/api/v1/auth/verify`, {
    method: "POST",
    headers: { Authorization: `Bearer ${signInBody.access_token}` },
  });
  if (!verify.ok) {
    throw new Error(`API rejected the token (${verify.status})`);
  }
  const verifyBody = await verify.json() as { valid?: boolean };
  expect(verifyBody.valid).toBe(true);
}
