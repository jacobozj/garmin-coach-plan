import { NextRequest } from "next/server";

const apiBase = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export async function GET(request: NextRequest, context: { params: Promise<{ id: string }> }) {
  const { id } = await context.params;
  const format = request.nextUrl.searchParams.get("format") === "csv" ? "csv" : "json";
  const token = process.env.INTERNAL_API_TOKEN;
  const upstream = await fetch(`${apiBase}/api/reports/snapshots/${encodeURIComponent(id)}/export?format=${format}`, {
    cache: "no-store",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("Content-Type") ?? "application/octet-stream",
      "Content-Disposition": upstream.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
