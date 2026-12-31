import { test as base, expect } from "@playwright/test";

const configuredSupabaseHost = process.env.CONFIGURED_SUPABASE_HOST ?? "";

export const test = base.extend<{ cloudSupabaseGuard: void }>({
  cloudSupabaseGuard: [
    async ({ page }, use) => {
      const attempted: string[] = [];
      page.on("request", (request) => {
        try {
          const hostname = new URL(request.url()).hostname;
          if (
            hostname !== configuredSupabaseHost
            && (hostname === "supabase.co" || hostname.endsWith(".supabase.co"))
          ) {
            attempted.push(request.url());
          }
        } catch {
          // Non-URL request schemes are ignored.
        }
      });
      await use();
      expect(attempted, "browser attempted a *.supabase.co request").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
