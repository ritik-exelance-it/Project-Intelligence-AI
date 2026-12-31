import { test, expect } from "./fixtures";

const apiUrl = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const supabaseUrl = (process.env.SUPABASE_URL ?? "http://127.0.0.1:54321").replace(/\/$/, "");
const anonKey = process.env.SUPABASE_ANON_KEY ?? "";
const adminEmail = process.env.TEST_ADMIN_EMAIL ?? "";
const adminPassword = process.env.TEST_ADMIN_PASSWORD ?? "";
const userEmail = process.env.TEST_USER_EMAIL ?? "";
const userPassword = process.env.TEST_USER_PASSWORD ?? "";

type State = {
  projectId?: string;
  documentId?: string;
  uniqueWord?: string;
  pendingDocumentId?: string;
  rejectedDocumentId?: string;
  archivedProjectId?: string;
  archivedDocumentId?: string;
  archivedWord?: string;
};

const state: State = {};

async function signIn(email: string, password: string): Promise<string> {
  const response = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      Authorization: `Bearer ${anonKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });
  expect(response.ok, `local sign-in failed (${response.status})`).toBe(true);
  const body = await response.json() as { access_token?: string };
  expect(body.access_token).toBeTruthy();
  return body.access_token!;
}

async function createProject(request: any, token: string, name: string) {
  const response = await request.post(`${apiUrl}/api/v1/projects`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      name,
      slug: `${name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${Date.now()}`,
      description: "Phase 4 Playwright test",
      objectives: "",
      tech_stack: {},
    },
  });
  expect(response.ok(), `project create failed (${response.status()})`).toBe(true);
  return (await response.json()).id as string;
}

async function uploadDocument(
  request: any,
  token: string,
  projectId: string,
  title: string,
  word: string,
) {
  const response = await request.post(`${apiUrl}/api/v1/documents/upload`, {
    headers: { Authorization: `Bearer ${token}` },
    multipart: {
      project_id: projectId,
      title,
      file: {
        name: `${word}.txt`,
        mimeType: "text/plain",
        buffer: Buffer.from(`${word} is a unique Phase 4 search marker.`),
      },
    },
  });
  expect(response.ok(), `upload failed (${response.status()})`).toBe(true);
  return (await response.json()).id as string;
}

async function waitForDocumentStatus(
  request: any,
  token: string,
  documentId: string,
  status: string,
) {
  await expect.poll(
    async () => {
      const response = await request.get(`${apiUrl}/api/v1/documents/${documentId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok()) return "error";
      return (await response.json()).status as string;
    },
    { timeout: 120_000, intervals: [1_000, 2_000, 5_000] },
  ).toBe(status);
}

async function approve(request: any, token: string, documentId: string) {
  const response = await request.post(`${apiUrl}/api/v1/documents/${documentId}/approve`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(response.ok(), `approve failed (${response.status()})`).toBe(true);
}

async function reject(request: any, token: string, documentId: string) {
  const response = await request.post(`${apiUrl}/api/v1/documents/${documentId}/reject`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(response.ok(), `reject failed (${response.status()})`).toBe(true);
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

test.describe.configure({ mode: "serial" });

test.beforeAll(() => {
  expect(adminEmail).toBeTruthy();
  expect(adminPassword).toBeTruthy();
  expect(userEmail).toBeTruthy();
  expect(userPassword).toBeTruthy();
  expect(anonKey).toBeTruthy();
});

test("upload approve index and search returns the right chunk", async ({ request }) => {
  const adminToken = await signIn(adminEmail, adminPassword);
  const userToken = await signIn(userEmail, userPassword);
  state.uniqueWord = `phase4${Date.now()}word`;
  state.projectId = await createProject(request, adminToken, `Phase4 ${Date.now()}`);
  state.documentId = await uploadDocument(
    request,
    adminToken,
    state.projectId!,
    `Phase4 approved ${Date.now()}`,
    state.uniqueWord!,
  );
  await waitForDocumentStatus(request, adminToken, state.documentId!, "pending_review");
  await approve(request, adminToken, state.documentId!);
  await waitForDocumentStatus(request, adminToken, state.documentId!, "indexed");

  const response = await search(request, userToken, {
    query: state.uniqueWord!,
    limit: 20,
  });
  expect(response.ok()).toBe(true);
  const body = await response.json();
  const result = body.results.find((row: any) => row.document_id === state.documentId);
  expect(result).toBeTruthy();
  expect(result.content).toContain(state.uniqueWord);
  expect(result.vector_rank !== null || result.keyword_rank !== null).toBe(true);
});

test("pending and rejected documents never appear", async ({ request }) => {
  const adminToken = await signIn(adminEmail, adminPassword);
  const userToken = await signIn(userEmail, userPassword);
  const pendingWord = `pending${Date.now()}word`;
  const rejectedWord = `rejected${Date.now()}word`;
  state.pendingDocumentId = await uploadDocument(
    request,
    adminToken,
    state.projectId!,
    `Pending ${Date.now()}`,
    pendingWord,
  );
  state.rejectedDocumentId = await uploadDocument(
    request,
    adminToken,
    state.projectId!,
    `Rejected ${Date.now()}`,
    rejectedWord,
  );
  await waitForDocumentStatus(request, adminToken, state.rejectedDocumentId!, "pending_review");
  await reject(request, adminToken, state.rejectedDocumentId!);
  await waitForDocumentStatus(request, adminToken, state.rejectedDocumentId!, "rejected");

  for (const [word, documentId] of [
    [pendingWord, state.pendingDocumentId],
    [rejectedWord, state.rejectedDocumentId],
  ] as const) {
    const response = await search(request, userToken, { query: word, limit: 20 });
    expect(response.ok()).toBe(true);
    const body = await response.json();
    expect(body.results.some((row: any) => row.document_id === documentId)).toBe(false);
  }
});

test("project_ids and document_ids filters work", async ({ request }) => {
  const adminToken = await signIn(adminEmail, adminPassword);
  const userToken = await signIn(userEmail, userPassword);
  const wrongProjectId = await createProject(request, adminToken, `Wrong ${Date.now()}`);
  const wrongDocumentId = await uploadDocument(
    request,
    adminToken,
    wrongProjectId,
    `Wrong doc ${Date.now()}`,
    `wrong${Date.now()}word`,
  );

  const projectResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    project_ids: [state.projectId],
    limit: 20,
  });
  expect(projectResponse.ok()).toBe(true);
  expect((await projectResponse.json()).results.some((row: any) => row.document_id === state.documentId)).toBe(true);

  const wrongProjectResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    project_ids: [wrongProjectId],
    limit: 20,
  });
  expect((await wrongProjectResponse.json()).results).toEqual([]);

  const documentResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    document_ids: [state.documentId],
    limit: 20,
  });
  expect((await documentResponse.json()).results.some((row: any) => row.document_id === state.documentId)).toBe(true);

  const wrongDocumentResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    document_ids: [wrongDocumentId],
    limit: 20,
  });
  expect((await wrongDocumentResponse.json()).results).toEqual([]);

  const emptyProjectResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    project_ids: [],
    limit: 20,
  });
  expect((await emptyProjectResponse.json()).results).toEqual([]);

  const emptyDocumentResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    document_ids: [],
    limit: 20,
  });
  expect((await emptyDocumentResponse.json()).results).toEqual([]);
});

test("archived project's documents disappear", async ({ request }) => {
  const adminToken = await signIn(adminEmail, adminPassword);
  const userToken = await signIn(userEmail, userPassword);
  state.archivedWord = `archived${Date.now()}word`;
  state.archivedProjectId = await createProject(request, adminToken, `Archived ${Date.now()}`);
  state.archivedDocumentId = await uploadDocument(
    request,
    adminToken,
    state.archivedProjectId!,
    `Archived doc ${Date.now()}`,
    state.archivedWord!,
  );
  await waitForDocumentStatus(request, adminToken, state.archivedDocumentId!, "pending_review");
  await approve(request, adminToken, state.archivedDocumentId!);
  await waitForDocumentStatus(request, adminToken, state.archivedDocumentId!, "indexed");

  const archiveResponse = await request.delete(`${apiUrl}/api/v1/projects/${state.archivedProjectId}`, {
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  expect(archiveResponse.ok()).toBe(true);

  const response = await search(request, userToken, {
    query: state.archivedWord!,
    limit: 20,
  });
  expect(response.ok()).toBe(true);
  expect((await response.json()).results.some((row: any) => row.document_id === state.archivedDocumentId)).toBe(false);
});

test("new version replaces old one", async () => {
  test.skip(
    true,
    "Current upload API always creates a new document and no endpoint uploads a new version.",
  );
});

test("normal user search and no-token refusal", async ({ request }) => {
  const userToken = await signIn(userEmail, userPassword);
  const normalResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    limit: 20,
  });
  expect(normalResponse.ok()).toBe(true);

  const noTokenResponse = await search(request, undefined, {
    query: state.uniqueWord!,
    limit: 20,
  });
  expect([401, 403]).toContain(noTokenResponse.status());
});

test("blank query and limit=21 return 422", async ({ request }) => {
  const userToken = await signIn(userEmail, userPassword);
  const blankResponse = await search(request, userToken, { query: "   ", limit: 10 });
  expect(blankResponse.status()).toBe(422);
  const limitResponse = await search(request, userToken, {
    query: state.uniqueWord!,
    limit: 21,
  });
  expect(limitResponse.status()).toBe(422);
});

test("rate limit returns 429 last", async ({ request }) => {
  const adminToken = await signIn(adminEmail, adminPassword);
  for (let index = 0; index < 60; index += 1) {
    const response = await search(request, adminToken, {
      query: state.uniqueWord!,
      limit: 20,
    });
    expect(response.ok()).toBe(true);
  }
  const limited = await search(request, adminToken, {
    query: state.uniqueWord!,
    limit: 20,
  });
  expect(limited.status()).toBe(429);
});
