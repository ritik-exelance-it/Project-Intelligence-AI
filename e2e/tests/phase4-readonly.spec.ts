import { test, expect } from "./fixtures";

const apiUrl = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const supabaseUrl = (process.env.SUPABASE_URL ?? "").replace(/\/$/, "");
const anonKey = process.env.SUPABASE_ANON_KEY ?? "";
const userEmail = process.env.TEST_USER_EMAIL ?? "";
const userPassword = process.env.TEST_USER_PASSWORD ?? "";

type Project = { id: string; status: string };
type Document = {
  id: string;
  project_id: string;
  status: string;
  current_version_id?: string | null;
};

async function signIn(): Promise<string> {
  const response = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      Authorization: `Bearer ${anonKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email: userEmail, password: userPassword }),
  });
  expect(response.ok, `cloud sign-in failed (${response.status})`).toBe(true);
  const body = await response.json() as { access_token?: string };
  expect(body.access_token).toBeTruthy();
  return body.access_token!;
}

async function requestJson(
  request: any,
  method: "GET" | "POST",
  url: string,
  token?: string,
  body?: unknown,
) {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await request.fetch(url, {
    method,
    headers,
    data: body,
  });
  expect(response.ok(), `${method} ${url} failed (${response.status()})`).toBe(true);
  return response.json();
}

async function search(
  request: any,
  token: string | undefined,
  body: Record<string, unknown>,
) {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  return request.post(`${apiUrl}/api/v1/search`, { headers, data: body });
}

function rareWord(text: string): string {
  const counts = new Map<string, number>();
  const stop = new Set([
    "about", "after", "again", "being", "could", "every", "from", "have",
    "into", "more", "other", "should", "their", "there", "these", "they",
    "this", "through", "under", "when", "where", "which", "while", "with",
    "would", "your",
  ]);
  for (const match of text.toLowerCase().match(/[a-z0-9]{5,}/g) ?? []) {
    counts.set(match, (counts.get(match) ?? 0) + 1);
  }
  const candidates = [...counts.entries()]
    .filter(([word]) => !stop.has(word))
    .sort((a, b) => a[1] - b[1] || a[0].localeCompare(b[0]));
  expect(candidates.length, "preview text has no searchable word").toBeGreaterThan(0);
  return candidates[0][0];
}

test("read-only Phase 4 search and filter check", async ({ request }) => {
  expect(anonKey).toBeTruthy();
  expect(userEmail).toBeTruthy();
  expect(userPassword).toBeTruthy();
  const token = await signIn();

  const projects = await requestJson(
    request,
    "GET",
    `${apiUrl}/api/v1/projects?status=active`,
    token,
  ) as Project[];
  const documents = await requestJson(
    request,
    "GET",
    `${apiUrl}/api/v1/documents`,
    token,
  ) as Document[];

  const activeProjectIds = new Set(
    projects.filter((project) => project.status === "active").map((project) => project.id),
  );
  const indexedDocument = documents.find(
    (document) =>
      document.status === "indexed"
      && activeProjectIds.has(document.project_id),
  );
  expect(indexedDocument, "no active-project indexed document found").toBeTruthy();
  const projectId = indexedDocument!.project_id;
  const documentId = indexedDocument!.id;

  const preview = await requestJson(
    request,
    "GET",
    `${apiUrl}/api/v1/documents/${documentId}/preview`,
    token,
  ) as { text?: string };
  const keyword = rareWord(preview.text ?? "");

  const exactResponse = await search(request, token, {
    query: keyword,
    project_ids: [projectId],
    document_ids: [documentId],
    limit: 20,
  });
  expect(exactResponse.ok()).toBe(true);
  const exactBody = await exactResponse.json();
  expect(exactBody.results.length).toBeGreaterThan(0);
  const exactResult = exactBody.results.find(
    (result: any) =>
      result.document_id === documentId
      && result.project_id === projectId
      && result.keyword_rank !== null,
  );
  expect(exactResult, `exact keyword ${keyword} did not produce a keyword rank`).toBeTruthy();

  const projectResponse = await search(request, token, {
    query: "information",
    project_ids: [projectId],
    limit: 20,
  });
  expect(projectResponse.ok()).toBe(true);
  const projectBody = await projectResponse.json();
  expect(projectBody.results.length).toBeGreaterThan(0);
  expect(
    projectBody.results.every((result: any) => result.project_id === projectId),
  ).toBe(true);

  const documentResponse = await search(request, token, {
    query: "information",
    document_ids: [documentId],
    limit: 20,
  });
  expect(documentResponse.ok()).toBe(true);
  const documentBody = await documentResponse.json();
  expect(documentBody.results.length).toBeGreaterThan(0);
  expect(
    documentBody.results.every((result: any) => result.document_id === documentId),
  ).toBe(true);

  const emptyProjectResponse = await search(request, token, {
    query: "information",
    project_ids: [],
    limit: 20,
  });
  expect((await emptyProjectResponse.json()).results).toEqual([]);

  const emptyDocumentResponse = await search(request, token, {
    query: "information",
    document_ids: [],
    limit: 20,
  });
  expect((await emptyDocumentResponse.json()).results).toEqual([]);

  const noTokenResponse = await search(request, undefined, {
    query: "information",
    limit: 20,
  });
  expect([401, 403]).toContain(noTokenResponse.status());

  const blankResponse = await search(request, token, { query: "   ", limit: 10 });
  expect(blankResponse.status()).toBe(422);
  const limitResponse = await search(request, token, {
    query: "information",
    limit: 21,
  });
  expect(limitResponse.status()).toBe(422);
});
