import { expect } from "@playwright/test";

function requireUrl(name: string, value: string | undefined): URL {
  if (!value) throw new Error(`${name} is required`);
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`${name} is not a valid URL`);
  }
  return url;
}

function requireCloudSupabaseUrl(value: string | undefined): string {
  const url = requireUrl("SUPABASE_URL", value);
  if (
    url.hostname !== "supabase.co"
    && !url.hostname.endsWith(".supabase.co")
  ) {
    throw new Error("SUPABASE_URL must be a hosted *.supabase.co URL");
  }
  return url.toString().replace(/\/$/, "");
}

function requireLocalUrl(name: string, value: string | undefined): string {
  const url = requireUrl(name, value);
  if (url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
    throw new Error(`${name} must use localhost or 127.0.0.1`);
  }
  return url.toString().replace(/\/$/, "");
}

export default async function globalSetup() {
  const supabaseUrl = requireCloudSupabaseUrl(process.env.SUPABASE_URL);
  const apiUrl = requireLocalUrl("API_URL", process.env.API_URL);
  requireLocalUrl("FRONTEND_URL", process.env.FRONTEND_URL);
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
    throw new Error(`Local Supabase sign-in failed (${signIn.status})`);
  }
  const signInBody = await signIn.json() as { access_token?: string };
  if (!signInBody.access_token) {
    throw new Error("Local Supabase sign-in returned no access token");
  }

  const verify = await fetch(`${apiUrl}/api/v1/auth/verify`, {
    method: "POST",
    headers: { Authorization: `Bearer ${signInBody.access_token}` },
  });
  if (!verify.ok) {
    throw new Error(`Local API rejected the local token (${verify.status})`);
  }
  const verifyBody = await verify.json() as { valid?: boolean };
  expect(verifyBody.valid).toBe(true);
}
